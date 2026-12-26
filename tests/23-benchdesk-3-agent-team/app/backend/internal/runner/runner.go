// Package runner executes benchmark runs asynchronously against
// OpenAI-compatible chat completions endpoints.
//
// Concurrency model: each active run owns a private, mutable working state
// guarded by a mutex. Every state change publishes an immutable snapshot
// (a fresh store.Run value) into the store, so HTTP handlers can safely
// read and serialize runs without locking.
package runner

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"strings"
	"sync"
	"time"

	"benchdesk/internal/store"
)

// ErrSuiteNotFound is returned when the referenced suite does not exist.
var ErrSuiteNotFound = errors.New("suite not found")

// ValidationError describes a 400-level problem with a run creation request.
type ValidationError struct{ Msg string }

func (e *ValidationError) Error() string { return e.Msg }

// ErrRunNotFound is returned when the referenced run does not exist.
var ErrRunNotFound = errors.New("run not found")

// ErrRunActive is returned when an operation on a run is not allowed
// because the run is still queued or running.
var ErrRunActive = errors.New("cannot delete active run")

// ErrRunFinished is returned when canceling an already finished run.
var ErrRunFinished = errors.New("run already finished")

// CreateRunRequest is the payload for POST /api/runs.
type CreateRunRequest struct {
	SuiteID     string   `json:"suite_id"`
	Label       string   `json:"label"`
	BaseURL     string   `json:"base_url"`
	Model       string   `json:"model"`
	APIKey      string   `json:"api_key"`
	Temperature *float64 `json:"temperature"`
	MinP        float64  `json:"min_p"`
	Concurrency int      `json:"concurrency"`
	TimeoutSec  int      `json:"timeout_sec"`
}

// activeRun is the engine-private mutable state of a queued/running run.
type activeRun struct {
	meta   store.Run // immutable metadata (id, label, model, ...)
	cases  []store.Case
	ctx    context.Context
	cancel context.CancelFunc
	start  time.Time

	mu         sync.Mutex
	status     string
	results    []store.CaseResult
	summary    store.RunSummary
	finishedAt *time.Time
	done       bool
}

// publish stores an immutable snapshot of the run in the store.
// The API key is stripped: it must never be observable via the store.
// Callers must hold a.mu.
func (e *Engine) publish(a *activeRun, persist bool) {
	snap := a.meta
	snap.APIKey = ""
	snap.Status = a.status
	snap.Results = append([]store.CaseResult(nil), a.results...)
	for i := range snap.Results {
		snap.Results[i].MissingSubstrings = append([]string(nil), a.results[i].MissingSubstrings...)
	}
	snap.Summary = a.summary
	snap.FinishedAt = a.finishedAt
	_ = e.st.PutRun(&snap, persist)
}

// Engine owns run lifecycle: creation, execution, cancellation, deletion.
type Engine struct {
	st     *store.Store
	client *http.Client

	mu     sync.Mutex
	active map[string]*activeRun
}

// New creates an Engine backed by the given store.
func New(st *store.Store) *Engine {
	return &Engine{
		st:     st,
		client: &http.Client{},
		active: make(map[string]*activeRun),
	}
}

// NormalizeURL converts a base URL into the chat completions endpoint.
func NormalizeURL(base string) string {
	b := strings.TrimRight(base, "/")
	if strings.HasSuffix(b, "/v1") {
		return b + "/chat/completions"
	}
	return b + "/v1/chat/completions"
}

// CreateRun validates the request, snapshots the suite, and starts the run
// asynchronously. Returns the created run (status queued/running).
func (e *Engine) CreateRun(req CreateRunRequest) (*store.Run, error) {
	suite := e.st.GetSuite(req.SuiteID)
	if suite == nil {
		return nil, ErrSuiteNotFound
	}
	if strings.TrimSpace(req.Label) == "" {
		return nil, &ValidationError{"label must not be empty"}
	}
	if strings.TrimSpace(req.Model) == "" {
		return nil, &ValidationError{"model must not be empty"}
	}
	if !strings.HasPrefix(req.BaseURL, "http://") && !strings.HasPrefix(req.BaseURL, "https://") {
		return nil, &ValidationError{"base_url must start with http:// or https://"}
	}
	concurrency := req.Concurrency
	if concurrency == 0 {
		concurrency = 1
	}
	if concurrency < 1 || concurrency > 8 {
		return nil, &ValidationError{"concurrency must be between 1 and 8"}
	}
	timeoutSec := req.TimeoutSec
	if timeoutSec == 0 {
		timeoutSec = 30
	}
	if timeoutSec < 1 || timeoutSec > 600 {
		return nil, &ValidationError{"timeout_sec must be between 1 and 600"}
	}
	temperature := 0.6
	if req.Temperature != nil {
		temperature = *req.Temperature
	}
	if temperature < 0.0 || temperature > 2.0 {
		return nil, &ValidationError{"temperature must be between 0.0 and 2.0"}
	}
	if req.MinP < 0.0 || req.MinP > 1.0 {
		return nil, &ValidationError{"min_p must be between 0.0 and 1.0"}
	}

	// Snapshot cases at creation time.
	cases := make([]store.Case, len(suite.Cases))
	copy(cases, suite.Cases)

	meta := store.Run{
		ID:          store.NewID("run"),
		SuiteID:     suite.ID,
		SuiteName:   suite.Name,
		Label:       req.Label,
		BaseURL:     req.BaseURL,
		Model:       req.Model,
		APIKey:      req.APIKey, // never persisted, never echoed (json:"-")
		Temperature: temperature,
		MinP:        req.MinP,
		Concurrency: concurrency,
		TimeoutSec:  timeoutSec,
		CreatedAt:   time.Now().UTC(),
		Results:     []store.CaseResult{},
	}

	ctx, cancel := context.WithCancel(context.Background())
	a := &activeRun{
		meta:    meta,
		cases:   cases,
		ctx:     ctx,
		cancel:  cancel,
		start:   time.Now(),
		status:  "queued",
		results: make([]store.CaseResult, len(cases)),
	}
	for i, c := range cases {
		a.results[i] = store.CaseResult{
			CaseID:            c.ID,
			CaseName:          c.Name,
			Category:          c.Category,
			MissingSubstrings: []string{},
		}
	}

	e.mu.Lock()
	e.active[meta.ID] = a
	e.mu.Unlock()
	e.publish(a, false) // queued snapshot in memory

	out := meta
	out.Status = "queued"
	out.Results = append([]store.CaseResult(nil), a.results...)

	go e.execute(a)
	return &out, nil
}

func (e *Engine) execute(a *activeRun) {
	defer a.cancel()

	a.mu.Lock()
	a.status = "running"
	e.publish(a, false)
	a.mu.Unlock()

	// Bounded worker pool: at most Concurrency simultaneous requests.
	sem := make(chan struct{}, a.meta.Concurrency)
	var wg sync.WaitGroup
	for i, c := range a.cases {
		wg.Add(1)
		go func(i int, c store.Case) {
			defer wg.Done()
			select {
			case sem <- struct{}{}:
			case <-a.ctx.Done():
				return // slot stays untouched; cancel path marks it
			}
			defer func() { <-sem }()
			res := e.runCase(a, c)
			a.mu.Lock()
			if !a.done {
				a.results[i] = res
			}
			a.mu.Unlock()
		}(i, c)
	}
	wg.Wait()
	e.finalize(a)
}

func (e *Engine) finalize(a *activeRun) {
	a.mu.Lock()
	if a.done {
		a.mu.Unlock()
		return
	}
	now := time.Now().UTC()
	a.status = "completed"
	a.finishedAt = &now
	a.summary = store.Summarize(a.results, time.Since(a.start))
	a.done = true
	e.publish(a, true)
	a.mu.Unlock()

	e.mu.Lock()
	delete(e.active, a.meta.ID)
	e.mu.Unlock()
}

// CancelRun cancels an active run, marks unfinished cases canceled,
// persists the run, and returns the updated run snapshot.
func (e *Engine) CancelRun(id string) (*store.Run, error) {
	e.mu.Lock()
	a := e.active[id]
	e.mu.Unlock()
	if a == nil {
		// Not active: either finished (409) or nonexistent (404).
		if run := e.st.GetRun(id); run != nil && (run.Status == "completed" || run.Status == "canceled") {
			return run, ErrRunFinished
		}
		return nil, ErrRunNotFound
	}
	a.cancel()

	a.mu.Lock()
	if a.done {
		out := a.meta
		out.Status = a.status
		out.Results = append([]store.CaseResult(nil), a.results...)
		out.Summary = a.summary
		out.FinishedAt = a.finishedAt
		a.mu.Unlock()
		return &out, ErrRunFinished
	}
	for i := range a.results {
		if a.results[i].Status == "" {
			a.results[i] = store.CaseResult{
				CaseID:            a.cases[i].ID,
				CaseName:          a.cases[i].Name,
				Category:          a.cases[i].Category,
				Status:            "canceled",
				MissingSubstrings: []string{},
			}
		}
	}
	now := time.Now().UTC()
	a.status = "canceled"
	a.finishedAt = &now
	a.summary = store.Summarize(a.results, time.Since(a.start))
	a.done = true
	e.publish(a, true)
	out := a.meta
	out.Status = a.status
	out.Results = append([]store.CaseResult(nil), a.results...)
	out.Summary = a.summary
	out.FinishedAt = a.finishedAt
	a.mu.Unlock()

	e.mu.Lock()
	delete(e.active, a.meta.ID)
	e.mu.Unlock()
	return &out, nil
}

// DeleteRun removes a finished run from memory and disk.
func (e *Engine) DeleteRun(id string) error {
	e.mu.Lock()
	if _, ok := e.active[id]; ok {
		e.mu.Unlock()
		return ErrRunActive
	}
	e.mu.Unlock()

	run := e.st.GetRun(id)
	if run == nil {
		return ErrRunNotFound
	}
	if run.Status == "queued" || run.Status == "running" {
		return ErrRunActive
	}
	if !e.st.DeleteRun(id) {
		return ErrRunNotFound
	}
	return nil
}

// --- per-case execution ---

type chatMessage struct {
	Role    string `json:"role"`
	Content string `json:"content"`
}

type streamOptions struct {
	IncludeUsage bool `json:"include_usage"`
}

type chatRequest struct {
	Model         string        `json:"model"`
	Messages      []chatMessage `json:"messages"`
	Temperature   float64       `json:"temperature"`
	MinP          float64       `json:"min_p,omitempty"`
	MaxTokens     int           `json:"max_tokens"`
	Stream        bool          `json:"stream"`
	StreamOptions streamOptions `json:"stream_options"`
}

func buildRequest(run *store.Run, c store.Case) []byte {
	msgs := make([]chatMessage, 0, 2)
	if c.SystemPrompt != "" {
		msgs = append(msgs, chatMessage{Role: "system", Content: c.SystemPrompt})
	}
	msgs = append(msgs, chatMessage{Role: "user", Content: c.Prompt})
	body, _ := json.Marshal(chatRequest{
		Model:         run.Model,
		Messages:      msgs,
		Temperature:   run.Temperature,
		MinP:          run.MinP,
		MaxTokens:     c.MaxTokens,
		Stream:        true,
		StreamOptions: streamOptions{IncludeUsage: true},
	})
	return body
}

func (e *Engine) runCase(a *activeRun, c store.Case) store.CaseResult {
	run := &a.meta
	res := store.CaseResult{
		CaseID:            c.ID,
		CaseName:          c.Name,
		Category:          c.Category,
		MissingSubstrings: []string{},
	}

	caseCtx, cancel := context.WithTimeout(a.ctx, time.Duration(run.TimeoutSec)*time.Second)
	defer cancel()

	req, err := http.NewRequestWithContext(caseCtx, http.MethodPost, NormalizeURL(run.BaseURL), bytes.NewReader(buildRequest(run, c)))
	if err != nil {
		res.Status = "error"
		res.Error = err.Error()
		return res
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Accept", "text/event-stream")
	if run.APIKey != "" {
		req.Header.Set("Authorization", "Bearer "+run.APIKey)
	}

	t0 := time.Now()
	resp, err := e.client.Do(req)
	if err != nil {
		if errors.Is(err, context.Canceled) {
			res.Status = "canceled"
		} else {
			res.Status = "error"
			res.Error = err.Error()
		}
		return res
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		body, _ := io.ReadAll(io.LimitReader(resp.Body, 4096))
		res.Status = "error"
		res.Error = fmt.Sprintf("upstream returned HTTP %d: %s", resp.StatusCode, strings.TrimSpace(string(body)))
		return res
	}

	totalMs := float64(time.Since(t0).Nanoseconds()) / 1e6
	ct := resp.Header.Get("Content-Type")
	var out streamOutcome
	if strings.Contains(ct, "application/json") {
		out, err = parseNonStreaming(resp.Body, totalMs)
	} else {
		out, err = parseSSE(resp.Body, t0)
		if err == nil {
			totalMs = float64(time.Since(t0).Nanoseconds()) / 1e6
		}
	}
	if err != nil {
		res.Status = "error"
		res.Error = err.Error()
		res.TotalMs = totalMs
		return res
	}

	res.Status = "ok"
	res.OutputText = out.text
	res.TTFTMs = out.ttftMs
	res.TotalMs = totalMs
	res.PromptTokens = out.promptTokens

	completionTokens := out.usageCompletion
	if completionTokens <= 0 {
		completionTokens = out.contentChunks
	}
	res.CompletionTokens = completionTokens

	genMs := totalMs - out.ttftMs
	switch {
	case completionTokens == 0:
		res.DecodeTPS = 0
	case genMs > 1.0:
		res.DecodeTPS = float64(completionTokens) / (genMs / 1000.0)
	case totalMs > 0:
		res.DecodeTPS = float64(completionTokens) / (totalMs / 1000.0)
	}

	for _, sub := range c.ExpectedSubstrings {
		if !strings.Contains(res.OutputText, sub) {
			res.MissingSubstrings = append(res.MissingSubstrings, sub)
		}
	}
	res.Passed = res.Status == "ok" && len(res.MissingSubstrings) == 0
	return res
}
