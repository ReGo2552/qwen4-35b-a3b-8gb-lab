package runner

import (
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"benchdesk/internal/store"
)

func newTestEngine(t *testing.T) (*Engine, *store.Store) {
	t.Helper()
	st, err := store.New(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	return New(st), st
}

func addSuite(st *store.Store, cases ...store.Case) *store.Suite {
	suite := &store.Suite{
		ID:        store.NewID("suite"),
		Name:      "test suite",
		CreatedAt: time.Now().UTC(),
		Cases:     cases,
	}
	if err := st.PutSuite(suite); err != nil {
		panic(err)
	}
	return suite
}

func waitForRun(t *testing.T, st *store.Store, id string) *store.Run {
	t.Helper()
	deadline := time.Now().Add(10 * time.Second)
	for time.Now().Before(deadline) {
		r := st.GetRun(id)
		if r != nil && (r.Status == "completed" || r.Status == "canceled") {
			return r
		}
		time.Sleep(5 * time.Millisecond)
	}
	t.Fatal("run did not finish in time")
	return nil
}

func writeSSE(w http.ResponseWriter, frames ...string) {
	flusher := w.(http.Flusher)
	w.Header().Set("Content-Type", "text/event-stream")
	w.WriteHeader(http.StatusOK)
	for _, f := range frames {
		fmt.Fprint(w, f)
		flusher.Flush()
	}
}

func TestNormalizeURL(t *testing.T) {
	cases := map[string]string{
		"http://h:1/v1":              "http://h:1/v1/chat/completions",
		"http://h:1/v1/":             "http://h:1/v1/chat/completions",
		"http://h:1":                 "http://h:1/v1/chat/completions",
		"http://h:1/":                "http://h:1/v1/chat/completions",
		"https://api.example.com/v1": "https://api.example.com/v1/chat/completions",
	}
	for in, want := range cases {
		if got := NormalizeURL(in); got != want {
			t.Errorf("NormalizeURL(%q) = %q, want %q", in, got, want)
		}
	}
}

func TestRunHappyPathSSE(t *testing.T) {
	eng, st := newTestEngine(t)
	var gotAuth, gotBody string
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/v1/chat/completions" {
			t.Errorf("unexpected path %q", r.URL.Path)
		}
		gotAuth = r.Header.Get("Authorization")
		b := make([]byte, 4096)
		n, _ := r.Body.Read(b)
		gotBody = string(b[:n])
		writeSSE(w,
			": keepalive comment\n\n",
			"\n",
			"data: {\"choices\":[{\"delta\":{\"reasoning_content\":\"think\"}}]}\n\n",
			"data: {\"choices\":[{\"delta\":{\"content\":\"func Add\"}}]}\n\n",
			"data: {\"choices\":[{\"delta\":{\"content\":\" a,b int\"}}]}\n\n",
			"data: {\"choices\":[],\"usage\":{\"prompt_tokens\":48,\"completion_tokens\":92}}\n\n",
			"data: [DONE]\n\n",
		)
	}))
	defer upstream.Close()

	suite := addSuite(st, store.Case{
		ID: "go_add", Name: "Go Add", Category: "code",
		Prompt: "Write Add", SystemPrompt: "Answer concisely.",
		MaxTokens: 256, ExpectedSubstrings: []string{"func Add"},
	})
	run, err := eng.CreateRun(CreateRunRequest{
		SuiteID: suite.ID, Label: "base", BaseURL: upstream.URL,
		Model: "m", APIKey: "sk-test", Temperature: ptr(0.6),
	})
	if err != nil {
		t.Fatal(err)
	}
	if run.Status != "queued" {
		t.Fatalf("initial status: %s", run.Status)
	}
	finished := waitForRun(t, st, run.ID)
	if finished.Status != "completed" {
		t.Fatalf("status: %s", finished.Status)
	}
	if len(finished.Results) != 1 {
		t.Fatalf("results: %d", len(finished.Results))
	}
	res := finished.Results[0]
	if res.Status != "ok" || !res.Passed {
		t.Fatalf("result: %+v", res)
	}
	if res.OutputText != "func Add a,b int" {
		t.Fatalf("output: %q", res.OutputText)
	}
	if res.TTFTMs <= 0 || res.TotalMs < res.TTFTMs {
		t.Fatalf("timing: ttft=%v total=%v", res.TTFTMs, res.TotalMs)
	}
	// usage.completion_tokens wins over chunk count (2 content chunks).
	if res.CompletionTokens != 92 {
		t.Fatalf("completion tokens: %d", res.CompletionTokens)
	}
	if res.PromptTokens != 48 {
		t.Fatalf("prompt tokens: %d", res.PromptTokens)
	}
	if res.DecodeTPS <= 0 {
		t.Fatalf("decode tps: %v", res.DecodeTPS)
	}
	if gotAuth != "Bearer sk-test" {
		t.Fatalf("auth header: %q", gotAuth)
	}
	var req chatRequest
	if err := json.Unmarshal([]byte(gotBody), &req); err != nil {
		t.Fatal(err)
	}
	if req.Model != "m" || !req.Stream || len(req.Messages) != 2 ||
		req.Messages[0].Role != "system" || req.Messages[1].Role != "user" ||
		req.MaxTokens != 256 || !req.StreamOptions.IncludeUsage {
		t.Fatalf("request body: %+v", req)
	}
	// Summary sanity.
	if finished.Summary.TotalCases != 1 || finished.Summary.PassedCases != 1 || finished.Summary.PassRate != 1 {
		t.Fatalf("summary: %+v", finished.Summary)
	}
	// api_key never persisted.
	diskRun := st.GetRun(run.ID)
	if diskRun.APIKey != "" {
		t.Fatal("api key leaked in store snapshot")
	}
}

func TestRunMissingSubstrings(t *testing.T) {
	eng, st := newTestEngine(t)
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		writeSSE(w, "data: {\"choices\":[{\"delta\":{\"content\":\"hello\"}}]}\n\ndata: [DONE]\n\n")
	}))
	defer upstream.Close()
	suite := addSuite(st, store.Case{ID: "c", Prompt: "p", ExpectedSubstrings: []string{"hello", "bye"}})
	run, err := eng.CreateRun(CreateRunRequest{SuiteID: suite.ID, Label: "l", BaseURL: upstream.URL, Model: "m"})
	if err != nil {
		t.Fatal(err)
	}
	finished := waitForRun(t, st, run.ID)
	res := finished.Results[0]
	if res.Passed {
		t.Fatal("should not pass")
	}
	if len(res.MissingSubstrings) != 1 || res.MissingSubstrings[0] != "bye" {
		t.Fatalf("missing: %v", res.MissingSubstrings)
	}
}

func TestRunBrokenSSEJSON(t *testing.T) {
	eng, st := newTestEngine(t)
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		writeSSE(w, "data: {\"choices\":[{\"delta\":{\"content\":\"ok\"}}]}\n\ndata: {corrupt!!!\n\ndata: [DONE]\n\n")
	}))
	defer upstream.Close()
	suite := addSuite(st, store.Case{ID: "c", Prompt: "p"})
	run, _ := eng.CreateRun(CreateRunRequest{SuiteID: suite.ID, Label: "l", BaseURL: upstream.URL, Model: "m"})
	finished := waitForRun(t, st, run.ID)
	res := finished.Results[0]
	if res.Status != "error" || res.Passed || res.Error == "" {
		t.Fatalf("expected graceful error, got %+v", res)
	}
}

func TestRunNon200(t *testing.T) {
	eng, st := newTestEngine(t)
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		http.Error(w, "boom", http.StatusInternalServerError)
	}))
	defer upstream.Close()
	suite := addSuite(st, store.Case{ID: "c", Prompt: "p"})
	run, _ := eng.CreateRun(CreateRunRequest{SuiteID: suite.ID, Label: "l", BaseURL: upstream.URL, Model: "m"})
	finished := waitForRun(t, st, run.ID)
	res := finished.Results[0]
	if res.Status != "error" || res.Error == "" {
		t.Fatalf("expected error, got %+v", res)
	}
	if finished.Summary.ErrorCases != 1 {
		t.Fatalf("summary: %+v", finished.Summary)
	}
}

func TestRunTimeout(t *testing.T) {
	eng, st := newTestEngine(t)
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		time.Sleep(1500 * time.Millisecond)
		writeSSE(w, "data: [DONE]\n\n")
	}))
	defer upstream.Close()
	suite := addSuite(st, store.Case{ID: "c", Prompt: "p"})
	run, _ := eng.CreateRun(CreateRunRequest{SuiteID: suite.ID, Label: "l", BaseURL: upstream.URL, Model: "m", TimeoutSec: 1})
	finished := waitForRun(t, st, run.ID)
	res := finished.Results[0]
	if res.Status != "error" {
		t.Fatalf("expected timeout error, got %+v", res)
	}
}

func TestNonStreamingFallback(t *testing.T) {
	eng, st := newTestEngine(t)
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		fmt.Fprint(w, `{"choices":[{"message":{"content":"plain answer"}}],"usage":{"prompt_tokens":5,"completion_tokens":7}}`)
	}))
	defer upstream.Close()
	suite := addSuite(st, store.Case{ID: "c", Prompt: "p", ExpectedSubstrings: []string{"plain"}})
	run, _ := eng.CreateRun(CreateRunRequest{SuiteID: suite.ID, Label: "l", BaseURL: upstream.URL, Model: "m"})
	finished := waitForRun(t, st, run.ID)
	res := finished.Results[0]
	if res.Status != "ok" || res.OutputText != "plain answer" || !res.Passed {
		t.Fatalf("result: %+v", res)
	}
	if res.CompletionTokens != 7 {
		t.Fatalf("tokens: %d", res.CompletionTokens)
	}
	// ttft == total for non-streaming.
	if res.TTFTMs != res.TotalMs {
		t.Fatalf("ttft %v != total %v", res.TTFTMs, res.TotalMs)
	}
}

func TestCompletionTokensChunkFallback(t *testing.T) {
	eng, st := newTestEngine(t)
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		writeSSE(w,
			"data: {\"choices\":[{\"delta\":{\"content\":\"a\"}}]}\n\n",
			"data: {\"choices\":[{\"delta\":{\"content\":\"b\"}}]}\n\n",
			"data: {\"choices\":[{\"delta\":{}}]}\n\n", // empty delta: not counted
			"data: [DONE]\n\n",
		)
	}))
	defer upstream.Close()
	suite := addSuite(st, store.Case{ID: "c", Prompt: "p"})
	run, _ := eng.CreateRun(CreateRunRequest{SuiteID: suite.ID, Label: "l", BaseURL: upstream.URL, Model: "m"})
	finished := waitForRun(t, st, run.ID)
	if finished.Results[0].CompletionTokens != 2 {
		t.Fatalf("tokens: %d", finished.Results[0].CompletionTokens)
	}
}

func TestMaxConcurrency(t *testing.T) {
	eng, st := newTestEngine(t)
	var inFlight, maxInFlight atomic.Int64
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		cur := inFlight.Add(1)
		for {
			max := maxInFlight.Load()
			if cur <= max || maxInFlight.CompareAndSwap(max, cur) {
				break
			}
		}
		time.Sleep(120 * time.Millisecond)
		inFlight.Add(-1)
		writeSSE(w, "data: {\"choices\":[{\"delta\":{\"content\":\"x\"}}]}\n\ndata: [DONE]\n\n")
	}))
	defer upstream.Close()

	var cases []store.Case
	for i := 0; i < 6; i++ {
		cases = append(cases, store.Case{ID: fmt.Sprintf("c%d", i), Prompt: "p"})
	}
	suite := addSuite(st, cases...)
	run, _ := eng.CreateRun(CreateRunRequest{SuiteID: suite.ID, Label: "l", BaseURL: upstream.URL, Model: "m", Concurrency: 2})
	finished := waitForRun(t, st, run.ID)
	if finished.Status != "completed" {
		t.Fatalf("status: %s", finished.Status)
	}
	if maxInFlight.Load() > 2 {
		t.Fatalf("max concurrency exceeded: %d", maxInFlight.Load())
	}
	if maxInFlight.Load() < 2 {
		t.Fatalf("expected concurrency to reach 2, got %d", maxInFlight.Load())
	}
}

func TestCancelMidFlight(t *testing.T) {
	eng, st := newTestEngine(t)
	release := make(chan struct{})
	requested := make(chan struct{}, 1)
	var once sync.Once
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		once.Do(func() { requested <- struct{}{} })
		select {
		case <-release:
		case <-r.Context().Done():
		}
	}))
	defer upstream.Close()

	suite := addSuite(st,
		store.Case{ID: "slow", Prompt: "p"},
		store.Case{ID: "slow2", Prompt: "p"},
	)
	run, err := eng.CreateRun(CreateRunRequest{
		SuiteID: suite.ID, Label: "l", BaseURL: upstream.URL, Model: "m", Concurrency: 1,
	})
	if err != nil {
		t.Fatal(err)
	}
	<-requested // first case is in flight
	canceled, err := eng.CancelRun(run.ID)
	if err != nil {
		t.Fatal(err)
	}
	close(release)
	if canceled.Status != "canceled" {
		t.Fatalf("status: %s", canceled.Status)
	}
	for _, res := range canceled.Results {
		if res.Status != "canceled" {
			t.Fatalf("case %s: %+v", res.CaseID, res)
		}
	}
	// Second cancel -> 409-style error.
	if _, err := eng.CancelRun(run.ID); err != ErrRunNotFound {
		// run may still be in active map until finalize; either way not cancellable.
		if err != ErrRunFinished {
			t.Fatalf("second cancel err: %v", err)
		}
	}
	// Persisted.
	deadline := time.Now().Add(5 * time.Second)
	for time.Now().Before(deadline) {
		if st.GetRun(run.ID).Status == "canceled" {
			break
		}
		time.Sleep(5 * time.Millisecond)
	}
	if st.GetRun(run.ID).Status != "canceled" {
		t.Fatal("canceled run not persisted")
	}
}

func TestValidationErrors(t *testing.T) {
	eng, st := newTestEngine(t)
	suite := addSuite(st, store.Case{ID: "c", Prompt: "p"})
	bad := []CreateRunRequest{
		{SuiteID: "nope", Label: "l", BaseURL: "http://x", Model: "m"},
		{SuiteID: suite.ID, Label: "", BaseURL: "http://x", Model: "m"},
		{SuiteID: suite.ID, Label: "l", BaseURL: "http://x", Model: ""},
		{SuiteID: suite.ID, Label: "l", BaseURL: "ftp://x", Model: "m"},
		{SuiteID: suite.ID, Label: "l", BaseURL: "http://x", Model: "m", Concurrency: 9},
		{SuiteID: suite.ID, Label: "l", BaseURL: "http://x", Model: "m", Concurrency: 0, TimeoutSec: 601},
		{SuiteID: suite.ID, Label: "l", BaseURL: "http://x", Model: "m", Temperature: ptr(2.5)},
		{SuiteID: suite.ID, Label: "l", BaseURL: "http://x", Model: "m", MinP: 1.5},
	}
	for i, req := range bad {
		if _, err := eng.CreateRun(req); err == nil {
			t.Fatalf("case %d: expected error", i)
		} else if _, ok := err.(*ValidationError); !ok && !isNotFound(err) {
			t.Fatalf("case %d: unexpected err type %T", i, err)
		}
	}
	// Defaults applied. Use a closed port so the connection fails fast.
	closed := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {}))
	closedURL := closed.URL
	closed.Close()
	run, err := eng.CreateRun(CreateRunRequest{SuiteID: suite.ID, Label: "l", BaseURL: closedURL, Model: "m"})
	if err != nil {
		t.Fatal(err)
	}
	if run.Concurrency != 1 || run.TimeoutSec != 30 || run.Temperature != 0.6 || run.MinP != 0 {
		t.Fatalf("defaults: %+v", run)
	}
	waitForRun(t, st, run.ID) // let it finish (will error, that's fine)
}

func TestSuiteSnapshotIsolation(t *testing.T) {
	eng, st := newTestEngine(t)
	block := make(chan struct{})
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		<-block
		writeSSE(w, "data: {\"choices\":[{\"delta\":{\"content\":\"x\"}}]}\n\ndata: [DONE]\n\n")
	}))
	defer upstream.Close()
	suite := addSuite(st, store.Case{ID: "c", Prompt: "p"})
	run, _ := eng.CreateRun(CreateRunRequest{SuiteID: suite.ID, Label: "l", BaseURL: upstream.URL, Model: "m"})
	// Delete suite while run is active.
	st.DeleteSuite(suite.ID)
	close(block)
	finished := waitForRun(t, st, run.ID)
	if finished.Status != "completed" || len(finished.Results) != 1 {
		t.Fatalf("run broken by suite deletion: %+v", finished)
	}
}

func ptr(f float64) *float64 { return &f }

func isNotFound(err error) bool { return err == ErrSuiteNotFound }
