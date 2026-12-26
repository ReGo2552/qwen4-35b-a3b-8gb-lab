// Package mockllm provides a controllable mock OpenAI-compatible
// chat-completions server (SSE streaming and non-streaming) used by the
// BenchDesk black-box test suite. It listens on 127.0.0.1 via httptest and
// selects behavior from a "{mock key=value ...}" directive embedded in the
// user prompt.
package mockllm

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

// Directive describes how the mock should answer a request. It is embedded
// in the user prompt via Directive.String() and parsed back with
// ParseDirective.
type Directive struct {
	// Scenario is one of: normal, nousage, nostream, broken, error500,
	// error429, hanging, slow.
	Scenario string
	// TTFT is the delay in milliseconds before the first content/reasoning
	// chunk is emitted.
	TTFT int
	// Chunk is the pause in milliseconds between consecutive chunks.
	Chunk int
	// Tokens is the number of content chunks emitted.
	Tokens int
	// Reasoning is the number of delta.reasoning_content chunks emitted
	// before the content chunks.
	Reasoning int
	// Usage is the usage.completion_tokens value reported in the final
	// chunk. Values <= 0 mean "same as Tokens".
	Usage int
}

// DefaultDirective returns a directive with sane defaults (normal scenario,
// 4 content chunks, no artificial delays).
func DefaultDirective() Directive {
	return Directive{Scenario: "normal", Tokens: 4}
}

// String renders the directive as a "{mock ...}" marker suitable for
// embedding in a prompt.
func (d Directive) String() string {
	if d.Scenario == "" {
		d.Scenario = "normal"
	}
	if d.Tokens == 0 {
		d.Tokens = 4
	}
	return fmt.Sprintf("{mock scenario=%s ttft=%d chunk=%d tokens=%d reasoning=%d usage=%d}",
		d.Scenario, d.TTFT, d.Chunk, d.Tokens, d.Reasoning, d.Usage)
}

// ParseDirective extracts a "{mock ...}" directive from a prompt string.
// If no directive (or a malformed one) is present, DefaultDirective is
// returned.
func ParseDirective(prompt string) Directive {
	d := DefaultDirective()
	start := strings.Index(prompt, "{mock")
	if start < 0 {
		return d
	}
	rest := prompt[start:]
	end := strings.Index(rest, "}")
	if end < 0 {
		return d
	}
	for _, field := range strings.Fields(rest[len("{mock"):end]) {
		kv := strings.SplitN(field, "=", 2)
		if len(kv) != 2 {
			continue
		}
		switch kv[0] {
		case "scenario":
			d.Scenario = kv[1]
		case "ttft", "chunk", "tokens", "reasoning", "usage":
			if n, err := strconv.Atoi(kv[1]); err == nil {
				switch kv[0] {
				case "ttft":
					d.TTFT = n
				case "chunk":
					d.Chunk = n
				case "tokens":
					d.Tokens = n
				case "reasoning":
					d.Reasoning = n
				case "usage":
					d.Usage = n
				}
			}
		}
	}
	if d.Tokens == 0 {
		d.Tokens = 4
	}
	if d.Scenario == "" {
		d.Scenario = "normal"
	}
	return d
}

// chatMessage is a single OpenAI chat message.
type chatMessage struct {
	Role    string `json:"role"`
	Content string `json:"content"`
}

// chatRequest is the subset of the OpenAI request body the mock cares about.
type chatRequest struct {
	Model    string        `json:"model"`
	Messages []chatMessage `json:"messages"`
	Stream   bool          `json:"stream"`
}

// RequestInfo is a recorded inbound request.
type RequestInfo struct {
	Path   string
	Auth   string // raw Authorization header value
	Model  string
	Stream bool
	Body   []byte
}

// Server is a controllable mock OpenAI server bound to 127.0.0.1.
type Server struct {
	ts     *httptest.Server
	mu     sync.Mutex
	authKey string
	requests []RequestInfo

	current     atomic.Int32
	maxInFlight atomic.Int32
}

// New starts a mock server on 127.0.0.1. Callers must Close it.
func New() *Server {
	s := &Server{}
	s.ts = httptest.NewServer(http.HandlerFunc(s.handle))
	return s
}

// URL returns the base URL of the mock server (e.g. http://127.0.0.1:PORT).
func (s *Server) URL() string { return s.ts.URL }

// Close shuts the mock server down.
func (s *Server) Close() { s.ts.Close() }

// SetAuth makes the mock require "Authorization: Bearer <key>" on every
// request; unauthenticated requests get 401. An empty key disables the check.
func (s *Server) SetAuth(key string) {
	s.mu.Lock()
	s.authKey = key
	s.mu.Unlock()
}

// Requests returns a copy of all recorded requests in arrival order.
func (s *Server) Requests() []RequestInfo {
	s.mu.Lock()
	defer s.mu.Unlock()
	out := make([]RequestInfo, len(s.requests))
	copy(out, s.requests)
	return out
}

// MaxInFlight returns the peak number of simultaneously in-flight requests.
func (s *Server) MaxInFlight() int { return int(s.maxInFlight.Load()) }

// ResetCounters zeroes the in-flight counters.
func (s *Server) ResetCounters() {
	s.current.Store(0)
	s.maxInFlight.Store(0)
}

func (s *Server) handle(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		writeError(w, http.StatusMethodNotAllowed, "method not allowed")
		return
	}
	if r.URL.Path != "/v1/chat/completions" && r.URL.Path != "/chat/completions" {
		writeError(w, http.StatusNotFound, "unknown path")
		return
	}
	body, _ := io.ReadAll(r.Body)

	s.mu.Lock()
	auth := s.authKey
	s.requests = append(s.requests, RequestInfo{
		Path:   r.URL.Path,
		Auth:   r.Header.Get("Authorization"),
		Body:   body,
	})
	s.mu.Unlock()

	if auth != "" && r.Header.Get("Authorization") != "Bearer "+auth {
		writeError(w, http.StatusUnauthorized, "invalid api key")
		return
	}

	var req chatRequest
	_ = json.Unmarshal(body, &req)

	s.mu.Lock()
	if n := len(s.requests); n > 0 {
		s.requests[n-1].Model = req.Model
		s.requests[n-1].Stream = req.Stream
	}
	s.mu.Unlock()

	// Track peak concurrency.
	cur := s.current.Add(1)
	defer s.current.Add(-1)
	for {
		old := s.maxInFlight.Load()
		if cur <= old || s.maxInFlight.CompareAndSwap(old, cur) {
			break
		}
	}

	prompt := ""
	for i := len(req.Messages) - 1; i >= 0; i-- {
		if req.Messages[i].Role == "user" {
			prompt = req.Messages[i].Content
			break
		}
	}
	d := ParseDirective(prompt)

	switch d.Scenario {
	case "error500":
		writeError(w, http.StatusInternalServerError, "mock upstream error")
	case "error429":
		writeError(w, http.StatusTooManyRequests, "mock rate limited")
	case "hanging":
		// Never respond until the client cancels the request.
		<-r.Context().Done()
	case "slow":
		select {
		case <-time.After(60 * time.Second):
		case <-r.Context().Done():
		}
	case "nostream":
		writeNonStreaming(w, d)
	case "broken":
		writeBrokenStream(w, d)
	default:
		writeStream(w, r, d)
	}
}

func writeStream(w http.ResponseWriter, r *http.Request, d Directive) {
	w.Header().Set("Content-Type", "text/event-stream")
	w.Header().Set("Cache-Control", "no-cache")
	w.WriteHeader(http.StatusOK)
	flusher, _ := w.(http.Flusher)
	flush := func() {
		if flusher != nil {
			flusher.Flush()
		}
	}
	flush()

	chunkPause := time.Duration(d.Chunk) * time.Millisecond
	if !sleepCtx(r.Context(), time.Duration(d.TTFT)*time.Millisecond) {
		return
	}
	for i := 0; i < d.Reasoning; i++ {
		if !writeChunk(w, map[string]any{"reasoning_content": fmt.Sprintf("think%d ", i)}, flush) {
			return
		}
		if !sleepCtx(r.Context(), chunkPause) {
			return
		}
	}
	for i := 0; i < d.Tokens; i++ {
		if !writeChunk(w, map[string]any{"content": fmt.Sprintf("tok%d ", i)}, flush) {
			return
		}
		if !sleepCtx(r.Context(), chunkPause) {
			return
		}
	}
	if d.Scenario != "nousage" {
		usage := d.Usage
		if usage <= 0 {
			usage = d.Tokens
		}
		writeEvent(w, map[string]any{
			"id":      "chatcmpl-mock",
			"object":  "chat.completion.chunk",
			"choices": []any{},
			"usage": map[string]any{
				"prompt_tokens":     7,
				"completion_tokens": usage,
				"total_tokens":      7 + usage,
			},
		}, flush)
	}
	writeRaw(w, "data: [DONE]\n\n", flush)
}

func writeBrokenStream(w http.ResponseWriter, d Directive) {
	w.Header().Set("Content-Type", "text/event-stream")
	w.Header().Set("Cache-Control", "no-cache")
	w.WriteHeader(http.StatusOK)
	flusher, _ := w.(http.Flusher)
	flush := func() {
		if flusher != nil {
			flusher.Flush()
		}
	}
	flush()
	n := d.Tokens
	if n > 2 {
		n = 2
	}
	for i := 0; i < n; i++ {
		writeChunk(w, map[string]any{"content": fmt.Sprintf("tok%d ", i)}, flush)
	}
	// Corrupted frame in the middle of the stream; no [DONE] follows.
	writeRaw(w, "data: {not-valid-json\n\n", flush)
}

func writeNonStreaming(w http.ResponseWriter, d Directive) {
	var sb strings.Builder
	for i := 0; i < d.Tokens; i++ {
		fmt.Fprintf(&sb, "tok%d ", i)
	}
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(map[string]any{
		"id":      "chatcmpl-mock",
		"object":  "chat.completion",
		"choices": []any{map[string]any{
			"index":         0,
			"message":       map[string]any{"role": "assistant", "content": sb.String()},
			"finish_reason": "stop",
		}},
		"usage": map[string]any{
			"prompt_tokens":     7,
			"completion_tokens": d.Tokens,
			"total_tokens":      7 + d.Tokens,
		},
	})
}

func writeChunk(w http.ResponseWriter, delta map[string]any, flush func()) bool {
	ok := writeEvent(w, map[string]any{
		"id":     "chatcmpl-mock",
		"object": "chat.completion.chunk",
		"choices": []any{map[string]any{
			"index":         0,
			"delta":         delta,
			"finish_reason": nil,
		}},
	}, flush)
	return ok
}

func writeEvent(w http.ResponseWriter, v any, flush func()) bool {
	b, err := json.Marshal(v)
	if err != nil {
		return false
	}
	return writeRaw(w, "data: "+string(b)+"\n\n", flush)
}

func writeRaw(w http.ResponseWriter, s string, flush func()) bool {
	if _, err := io.WriteString(w, s); err != nil {
		return false
	}
	if flush != nil {
		flush()
	}
	return true
}

// sleepCtx sleeps for d (or returns immediately if d <= 0). It returns false
// if the request context was canceled before the sleep completed.
func sleepCtx(ctx context.Context, d time.Duration) bool {
	if d <= 0 {
		return ctx.Err() == nil
	}
	t := time.NewTimer(d)
	defer t.Stop()
	select {
	case <-t.C:
		return true
	case <-ctx.Done():
		return false
	}
}

func writeError(w http.ResponseWriter, code int, msg string) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(code)
	_ = json.NewEncoder(w).Encode(map[string]string{"error": msg})
}