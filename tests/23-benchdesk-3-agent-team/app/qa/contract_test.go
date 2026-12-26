// Package qa contains the BenchDesk black-box test suite. It runs against
// any live server pointed at by BENCHDESK_URL; when the variable is unset,
// the black-box tests skip (unit tests of mockllm/qautil always run).
package qa

import (
	"net/http"
	"strings"
	"testing"
	"time"

	"benchdesk-qa/mockllm"
	"benchdesk-qa/qautil"
)

// newTestClient returns a client rooted at BENCHDESK_URL or skips.
func newTestClient(t *testing.T) *qautil.Client {
	t.Helper()
	return qautil.NewClient(qautil.RequireBaseURL(t))
}

func TestHealth(t *testing.T) {
	c := newTestClient(t)
	resp, err := c.Get("/health")
	if err != nil {
		t.Fatalf("GET /health: %v", err)
	}
	if resp.Status != http.StatusOK {
		t.Fatalf("status %d, want 200 (body: %s)", resp.Status, resp.Body)
	}
	var h struct {
		Status  string `json:"status"`
		Version string `json:"version"`
	}
	if err := qautil.Decode(resp.Body, &h); err != nil {
		t.Fatalf("decode: %v (body: %s)", err, resp.Body)
	}
	if h.Status != "ok" || h.Version != "1.0.0" {
		t.Fatalf("health = %+v, want status=ok version=1.0.0", h)
	}
}

func TestSuitesCRUD(t *testing.T) {
	c := newTestClient(t)

	cases := []qautil.Case{{
		ID:                 "go_add",
		Name:               "Go Add Function",
		Category:           "code",
		Prompt:             "Write a Go function Add(a, b int) int.",
		SystemPrompt:       "Answer concisely.",
		MaxTokens:          512,
		ExpectedSubstrings: []string{"func Add", "return"},
	}}
	s := qautil.CreateSuite(t, c, "QA CRUD Suite", cases)

	// Read back.
	resp, err := c.Get("/api/suites/" + s.ID)
	if err != nil {
		t.Fatalf("GET suite: %v", err)
	}
	if resp.Status != http.StatusOK {
		t.Fatalf("GET suite status %d, want 200", resp.Status)
	}
	var got qautil.Suite
	if err := qautil.Decode(resp.Body, &got); err != nil {
		t.Fatalf("decode suite: %v", err)
	}
	if got.ID != s.ID || got.Name != "QA CRUD Suite" {
		t.Fatalf("suite mismatch: %+v", got)
	}
	if _, err := time.Parse(time.RFC3339, got.CreatedAt); err != nil {
		t.Fatalf("created_at %q is not RFC3339: %v", got.CreatedAt, err)
	}
	if len(got.Cases) != 1 || got.Cases[0].ID != "go_add" || got.Cases[0].MaxTokens != 512 {
		t.Fatalf("cases mismatch: %+v", got.Cases)
	}

	// List contains it.
	resp, err = c.Get("/api/suites")
	if err != nil {
		t.Fatalf("GET suites: %v", err)
	}
	var list struct {
		Suites []qautil.Suite `json:"suites"`
	}
	if err := qautil.Decode(resp.Body, &list); err != nil {
		t.Fatalf("decode list: %v", err)
	}
	found := false
	for _, su := range list.Suites {
		if su.ID == s.ID {
			found = true
		}
	}
	if !found {
		t.Fatal("created suite missing from GET /api/suites")
	}

	// Delete -> 204, then 404 everywhere.
	resp, err = c.Delete("/api/suites/" + s.ID)
	if err != nil {
		t.Fatalf("DELETE suite: %v", err)
	}
	if resp.Status != http.StatusNoContent {
		t.Fatalf("DELETE status %d, want 204", resp.Status)
	}
	if len(resp.Body) != 0 {
		t.Fatalf("DELETE body should be empty, got %q", resp.Body)
	}
	resp, err = c.Get("/api/suites/" + s.ID)
	if err != nil {
		t.Fatalf("GET deleted suite: %v", err)
	}
	if resp.Status != http.StatusNotFound {
		t.Fatalf("GET deleted suite status %d, want 404", resp.Status)
	}
	if _, ok := qautil.ErrorJSON(resp.Body); !ok {
		t.Fatalf("404 body is not {\"error\":...}: %s", resp.Body)
	}
	resp, err = c.Delete("/api/suites/" + s.ID)
	if err != nil {
		t.Fatalf("DELETE again: %v", err)
	}
	if resp.Status != http.StatusNotFound {
		t.Fatalf("DELETE again status %d, want 404", resp.Status)
	}
}

func TestSuitesDefaults(t *testing.T) {
	c := newTestClient(t)
	// Case with only id+prompt: name defaults to id, category "general",
	// max_tokens 256, expected_substrings [].
	s := qautil.CreateSuite(t, c, "QA Defaults Suite", []qautil.Case{{
		ID:     "bare_case",
		Prompt: "say hi",
	}})
	if len(s.Cases) != 1 {
		t.Fatalf("cases: %+v", s.Cases)
	}
	got := s.Cases[0]
	if got.Name != "bare_case" {
		t.Errorf("case name default = %q, want %q", got.Name, "bare_case")
	}
	if got.Category != "general" {
		t.Errorf("case category default = %q, want %q", got.Category, "general")
	}
	if got.MaxTokens != 256 {
		t.Errorf("case max_tokens default = %d, want 256", got.MaxTokens)
	}
	if got.ExpectedSubstrings == nil || len(got.ExpectedSubstrings) != 0 {
		t.Errorf("expected_substrings default = %v, want []", got.ExpectedSubstrings)
	}
	// Cleanup.
	if _, err := c.Delete("/api/suites/" + s.ID); err != nil {
		t.Fatalf("cleanup: %v", err)
	}
}

func TestSuitesListSortedNewestFirst(t *testing.T) {
	c := newTestClient(t)
	one := qautil.CreateSuite(t, c, "QA Order Older", []qautil.Case{{ID: "x", Prompt: "p"}})
	// created_at has second granularity; wait to guarantee distinct order.
	time.Sleep(1100 * time.Millisecond)
	two := qautil.CreateSuite(t, c, "QA Order Newer", []qautil.Case{{ID: "x", Prompt: "p"}})
	defer func() {
		c.Delete("/api/suites/" + one.ID)
		c.Delete("/api/suites/" + two.ID)
	}()

	resp, err := c.Get("/api/suites")
	if err != nil {
		t.Fatalf("GET suites: %v", err)
	}
	var list struct {
		Suites []qautil.Suite `json:"suites"`
	}
	if err := qautil.Decode(resp.Body, &list); err != nil {
		t.Fatalf("decode: %v", err)
	}
	iOne, iTwo := -1, -1
	for i, su := range list.Suites {
		if su.ID == one.ID {
			iOne = i
		}
		if su.ID == two.ID {
			iTwo = i
		}
	}
	if iOne < 0 || iTwo < 0 {
		t.Fatal("suites missing from list")
	}
	if iTwo > iOne {
		t.Fatalf("list not newest-first: newer %q at %d, older %q at %d", two.ID, iTwo, one.ID, iOne)
	}
}

func TestSuitesValidation(t *testing.T) {
	c := newTestClient(t)

	tests := []struct {
		name string
		body string
	}{
		{"empty name", `{"name":"   ","cases":[{"id":"c1","prompt":"p"}]}`},
		{"missing name", `{"cases":[{"id":"c1","prompt":"p"}]}`},
		{"empty cases", `{"name":"x","cases":[]}`},
		{"missing cases", `{"name":"x"}`},
		{"duplicate case ids", `{"name":"x","cases":[{"id":"dup","prompt":"p"},{"id":"dup","prompt":"q"}]}`},
		{"empty case id", `{"name":"x","cases":[{"id":"","prompt":"p"}]}`},
		{"empty prompt", `{"name":"x","cases":[{"id":"c1","prompt":"  "}]}`},
		{"negative max_tokens", `{"name":"x","cases":[{"id":"c1","prompt":"p","max_tokens":-1}]}`},
		{"max_tokens too big", `{"name":"x","cases":[{"id":"c1","prompt":"p","max_tokens":32769}]}`},
		{"broken json", `{"name":"x","cases":[`},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			resp, err := c.Do(http.MethodPost, "/api/suites", []byte(tc.body))
			if err != nil {
				t.Fatalf("%v", err)
			}
			if resp.Status != http.StatusBadRequest {
				t.Fatalf("status %d, want 400 (body: %s)", resp.Status, resp.Body)
			}
			if msg, ok := qautil.ErrorJSON(resp.Body); !ok {
				t.Fatalf("error body not {\"error\":...}: %s (msg %q)", resp.Body, msg)
			}
			if ct := resp.ContentType; !strings.HasPrefix(ct, "application/json") {
				t.Fatalf("error content-type %q", ct)
			}
		})
	}
	// Boundary values must be accepted: max_tokens == 32768 and == 1.
	for _, mt := range []int{1, 32768} {
		body := map[string]any{"name": "QA Boundary", "cases": []map[string]any{{
			"id": "c1", "prompt": "p", "max_tokens": mt,
		}}}
		resp, err := c.PostJSON("/api/suites", body)
		if err != nil {
			t.Fatalf("%v", err)
		}
		if resp.Status != http.StatusCreated {
			t.Fatalf("max_tokens=%d: status %d, want 201 (body: %s)", mt, resp.Status, resp.Body)
		}
		var s qautil.Suite
		qautil.Decode(resp.Body, &s)
		c.Delete("/api/suites/" + s.ID)
	}
}

func TestRunsValidation(t *testing.T) {
	c := newTestClient(t)
	s := qautil.CreateSuite(t, c, "QA Runs Validation", []qautil.Case{{
		ID:     "c1",
		Prompt: qautil.PromptWith("p", mockllm.DefaultDirective()),
	}})
	defer c.Delete("/api/suites/" + s.ID)

	mock := mockllm.New()
	defer mock.Close()

	type badReq struct {
		name string
		req  map[string]any
		want int
	}
	base := func() map[string]any {
		return map[string]any{
			"suite_id": s.ID,
			"label":    "lbl",
			"base_url": mock.URL(),
			"model":    "qa-model",
		}
	}
	tests := []badReq{
		{"unknown suite", func() map[string]any { r := base(); r["suite_id"] = "suite-does-not-exist"; return r }(), 404},
		{"empty label", func() map[string]any { r := base(); r["label"] = ""; return r }(), 400},
		{"empty model", func() map[string]any { r := base(); r["model"] = ""; return r }(), 400},
		{"base_url no scheme", func() map[string]any { r := base(); r["base_url"] = "127.0.0.1:9999"; return r }(), 400},
		{"base_url ftp", func() map[string]any { r := base(); r["base_url"] = "ftp://example.com"; return r }(), 400},
		{"concurrency 9", func() map[string]any { r := base(); r["concurrency"] = 9; return r }(), 400},
		{"concurrency 0 is default not error", nil, 202}, // handled separately
		{"timeout 601", func() map[string]any { r := base(); r["timeout_sec"] = 601; return r }(), 400},
		{"temperature 2.1", func() map[string]any { r := base(); r["temperature"] = 2.1; return r }(), 400},
		{"min_p 1.5", func() map[string]any { r := base(); r["min_p"] = 1.5; return r }(), 400},
	}
	for _, tc := range tests {
		if tc.name == "concurrency 0 is default not error" {
			continue
		}
		t.Run(tc.name, func(t *testing.T) {
			resp, err := c.PostJSON("/api/runs", tc.req)
			if err != nil {
				t.Fatalf("%v", err)
			}
			if resp.Status != tc.want {
				t.Fatalf("status %d, want %d (body: %s)", resp.Status, tc.want, resp.Body)
			}
			if tc.want != 202 {
				if _, ok := qautil.ErrorJSON(resp.Body); !ok {
					t.Fatalf("error body not {\"error\":...}: %s", resp.Body)
				}
			}
		})
	}

	// concurrency omitted/0 -> default 1; timeout omitted -> 30; temperature
	// omitted -> 0.6; min_p omitted -> 0.
	run := qautil.CreateRun(t, c, qautil.RunRequest{
		SuiteID: s.ID,
		Label:   "qa-defaults",
		BaseURL: mock.URL(),
		Model:   "qa-model",
	})
	if run.Concurrency != 1 {
		t.Errorf("default concurrency = %d, want 1", run.Concurrency)
	}
	if run.TimeoutSec != 30 {
		t.Errorf("default timeout_sec = %d, want 30", run.TimeoutSec)
	}
	if run.Temperature != 0.6 {
		t.Errorf("default temperature = %v, want 0.6", run.Temperature)
	}
	if run.MinP != 0 {
		t.Errorf("default min_p = %v, want 0", run.MinP)
	}
	if run.Status != "queued" && run.Status != "running" {
		t.Errorf("initial status = %q, want queued|running", run.Status)
	}
	qautil.WaitForRun(t, c, run.ID, 30*time.Second)

	// Unknown run endpoints.
	resp, err := c.Get("/api/runs/run-does-not-exist")
	if err != nil {
		t.Fatalf("%v", err)
	}
	if resp.Status != 404 {
		t.Errorf("GET unknown run status %d, want 404", resp.Status)
	}
	resp, err = c.Do(http.MethodPost, "/api/runs/run-does-not-exist/cancel", nil)
	if err != nil {
		t.Fatalf("%v", err)
	}
	if resp.Status != 404 {
		t.Errorf("cancel unknown run status %d, want 404", resp.Status)
	}
}

func TestAPIKeyForwardedButNotLeaked(t *testing.T) {
	c := newTestClient(t)
	s := qautil.CreateSuite(t, c, "QA API Key", []qautil.Case{{
		ID:     "c1",
		Prompt: qautil.PromptWith("p", mockllm.DefaultDirective()),
	}})
	defer c.Delete("/api/suites/" + s.ID)

	const secret = "sk-qa-secret-9f3a"
	mock := mockllm.New()
	defer mock.Close()
	mock.SetAuth(secret)

	run := qautil.CreateRun(t, c, qautil.RunRequest{
		SuiteID: s.ID,
		Label:   "qa-apikey",
		BaseURL: mock.URL(),
		Model:   "qa-model",
		APIKey:  secret,
	})
	qautil.WaitForRun(t, c, run.ID, 30*time.Second)

	// Mock must have seen the Bearer header.
	reqs := mock.Requests()
	if len(reqs) == 0 {
		t.Fatal("mock received no requests")
	}
	if reqs[0].Auth != "Bearer "+secret {
		t.Errorf("Authorization header = %q, want %q", reqs[0].Auth, "Bearer "+secret)
	}

	// api_key must never appear in GET responses (raw bytes).
	for _, path := range []string{"/api/runs/" + run.ID, "/api/runs"} {
		resp, err := c.Get(path)
		if err != nil {
			t.Fatalf("GET %s: %v", path, err)
		}
		if strings.Contains(string(resp.Body), secret) {
			t.Errorf("api_key leaked in GET %s: %s", path, resp.Body)
		}
	}

	// Without api_key the Authorization header must be absent.
	mock2 := mockllm.New()
	defer mock2.Close()
	run2 := qautil.CreateRun(t, c, qautil.RunRequest{
		SuiteID: s.ID,
		Label:   "qa-nokey",
		BaseURL: mock2.URL(),
		Model:   "qa-model",
	})
	qautil.WaitForRun(t, c, run2.ID, 30*time.Second)
	reqs2 := mock2.Requests()
	if len(reqs2) == 0 {
		t.Fatal("mock2 received no requests")
	}
	if reqs2[0].Auth != "" {
		t.Errorf("unexpected Authorization header without api_key: %q", reqs2[0].Auth)
	}
}

func TestMetricsAccuracy(t *testing.T) {
	c := newTestClient(t)
	// 5 cases with known directive parameters.
	cases := []qautil.Case{
		{ID: "m1_stream", Prompt: qautil.PromptWith("stream case", mockllm.Directive{TTFT: 100, Chunk: 20, Tokens: 10, Usage: 10}), ExpectedSubstrings: []string{"tok5"}},
		{ID: "m2_reasoning", Prompt: qautil.PromptWith("reasoning case", mockllm.Directive{TTFT: 50, Chunk: 10, Tokens: 5, Reasoning: 2}), ExpectedSubstrings: []string{"goodbye"}},
		{ID: "m3_nousage", Prompt: qautil.PromptWith("no usage case", mockllm.Directive{Scenario: "nousage", TTFT: 30, Chunk: 10, Tokens: 6})},
		{ID: "m4_nostream", Prompt: qautil.PromptWith("nostream case", mockllm.Directive{Scenario: "nostream", Tokens: 4})},
		{ID: "m5_error500", Prompt: qautil.PromptWith("error case", mockllm.Directive{Scenario: "error500"})},
	}
	s := qautil.CreateSuite(t, c, "QA Metrics", cases)
	defer c.Delete("/api/suites/" + s.ID)

	mock := mockllm.New()
	defer mock.Close()

	run := qautil.CreateRun(t, c, qautil.RunRequest{
		SuiteID:     s.ID,
		Label:       "qa-metrics",
		BaseURL:     mock.URL(),
		Model:       "qa-model",
		Concurrency: 2,
		TimeoutSec:  30,
	})
	r := qautil.WaitForRun(t, c, run.ID, 60*time.Second)

	if r.Status != "completed" {
		t.Fatalf("run status = %q, want completed", r.Status)
	}
	sum := r.Summary
	if sum.TotalCases != 5 {
		t.Errorf("total_cases = %d, want 5", sum.TotalCases)
	}
	if sum.ErrorCases != 1 {
		t.Errorf("error_cases = %d, want 1", sum.ErrorCases)
	}
	if sum.PassedCases != 3 {
		t.Errorf("passed_cases = %d, want 3 (m1, m3, m4)", sum.PassedCases)
	}
	qautil.AssertClose(t, "pass_rate", sum.PassRate, 0.6, 1e-9)
	if sum.TotalCompletionTokens != 10+5+6+4 {
		t.Errorf("total_completion_tokens = %d, want 25", sum.TotalCompletionTokens)
	}

	// Results must be in suite case order.
	if len(r.Results) != 5 {
		t.Fatalf("results len = %d, want 5", len(r.Results))
	}
	byID := map[string]qautil.CaseResult{}
	for i, res := range r.Results {
		want := cases[i].ID
		if res.CaseID != want {
			t.Fatalf("results[%d].case_id = %q, want %q", i, res.CaseID, want)
		}
		byID[res.CaseID] = res
	}

	m1 := byID["m1_stream"]
	if m1.Status != "ok" || !m1.Passed {
		t.Errorf("m1: status=%q passed=%v err=%q", m1.Status, m1.Passed, m1.Error)
	}
	if m1.CompletionTokens != 10 {
		t.Errorf("m1 completion_tokens = %d, want 10 (usage)", m1.CompletionTokens)
	}
	if m1.TTFTMs < 90 {
		t.Errorf("m1 ttft_ms = %v, want >= ~100", m1.TTFTMs)
	}
	if !strings.Contains(m1.OutputText, "tok5") {
		t.Errorf("m1 output_text = %q", m1.OutputText)
	}

	m2 := byID["m2_reasoning"]
	if m2.Status != "ok" {
		t.Errorf("m2 status = %q (err %q), want ok", m2.Status, m2.Error)
	}
	if m2.Passed {
		t.Errorf("m2 should fail on missing substring")
	}
	if len(m2.MissingSubstrings) != 1 || m2.MissingSubstrings[0] != "goodbye" {
		t.Errorf("m2 missing_substrings = %v, want [goodbye]", m2.MissingSubstrings)
	}

	m3 := byID["m3_nousage"]
	if m3.Status != "ok" || !m3.Passed {
		t.Errorf("m3: status=%q passed=%v err=%q", m3.Status, m3.Passed, m3.Error)
	}
	if m3.CompletionTokens != 6 {
		t.Errorf("m3 completion_tokens = %d, want 6 (chunk count fallback)", m3.CompletionTokens)
	}

	m4 := byID["m4_nostream"]
	if m4.Status != "ok" || !m4.Passed {
		t.Errorf("m4: status=%q passed=%v err=%q", m4.Status, m4.Passed, m4.Error)
	}
	if m4.CompletionTokens != 4 {
		t.Errorf("m4 completion_tokens = %d, want 4", m4.CompletionTokens)
	}
	if diff := m4.TTFTMs - m4.TotalMs; diff < -2 || diff > 2 {
		t.Errorf("m4 nostream: ttft_ms=%v total_ms=%v, want ttft==total", m4.TTFTMs, m4.TotalMs)
	}

	m5 := byID["m5_error500"]
	if m5.Status != "error" || m5.Passed {
		t.Errorf("m5: status=%q passed=%v, want error/false", m5.Status, m5.Passed)
	}
	if m5.Error == "" {
		t.Errorf("m5 error message must be non-empty")
	}

	// Per-result decode_tps recomputation (contract formula).
	for _, res := range r.Results {
		if res.Status != "ok" {
			continue
		}
		want := qautil.DecodeTPS(res.CompletionTokens, res.TTFTMs, res.TotalMs)
		tol := 0.05*want + 1.0
		qautil.AssertClose(t, "decode_tps["+res.CaseID+"]", res.DecodeTPS, want, tol)
	}

	// Percentiles recomputed from raw results[] must match the summary.
	var ttfts, tps []float64
	for _, res := range r.Results {
		if res.Status != "ok" {
			continue
		}
		ttfts = append(ttfts, res.TTFTMs)
		tps = append(tps, res.DecodeTPS)
	}
	qautil.AssertClose(t, "ttft_p50_ms", sum.TTFTP50Ms, qautil.Percentile(ttfts, 0.50), 1.0)
	qautil.AssertClose(t, "ttft_p95_ms", sum.TTFTP95Ms, qautil.Percentile(ttfts, 0.95), 1.0)
	qautil.AssertClose(t, "decode_tps_p50", sum.DecodeTPSP50, qautil.Percentile(tps, 0.50), 0.05*sum.DecodeTPSP50+1.0)
	qautil.AssertClose(t, "decode_tps_p95", sum.DecodeTPSP95, qautil.Percentile(tps, 0.95), 0.05*sum.DecodeTPSP95+1.0)

	// decode_tps_mean over ok results.
	var mean float64
	for _, v := range tps {
		mean += v
	}
	mean /= float64(len(tps))
	qautil.AssertClose(t, "decode_tps_mean", sum.DecodeTPSMean, mean, 0.05*mean+1.0)
}

func TestRunsFilters(t *testing.T) {
	c := newTestClient(t)
	s := qautil.CreateSuite(t, c, "QA Filters", []qautil.Case{{
		ID:     "c1",
		Prompt: qautil.PromptWith("p", mockllm.DefaultDirective()),
	}})
	defer c.Delete("/api/suites/" + s.ID)
	mock := mockllm.New()
	defer mock.Close()

	run := qautil.CreateRun(t, c, qautil.RunRequest{
		SuiteID: s.ID, Label: "qa-filter", BaseURL: mock.URL(), Model: "qa-model",
	})
	qautil.WaitForRun(t, c, run.ID, 30*time.Second)

	resp, err := c.Get("/api/runs?suite_id=" + s.ID)
	if err != nil {
		t.Fatalf("%v", err)
	}
	var list struct {
		Runs []qautil.Run `json:"runs"`
	}
	if err := qautil.Decode(resp.Body, &list); err != nil {
		t.Fatalf("decode: %v", err)
	}
	found := false
	for _, r := range list.Runs {
		if r.ID == run.ID {
			found = true
		}
	}
	if !found {
		t.Fatal("run missing from ?suite_id filter")
	}

	resp, err = c.Get("/api/runs?suite_id=" + s.ID + "&status=" + r0Status(run))
	if err != nil {
		t.Fatalf("%v", err)
	}
	if err := qautil.Decode(resp.Body, &list); err != nil {
		t.Fatalf("decode: %v", err)
	}
	for _, r := range list.Runs {
		if r.Status != r0Status(run) {
			t.Fatalf("status filter leaked run with status %q", r.Status)
		}
	}
}

// r0Status returns the terminal status of a run we just waited for.
func r0Status(r qautil.Run) string {
	if r.Status == "" {
		return "completed"
	}
	return r.Status
}