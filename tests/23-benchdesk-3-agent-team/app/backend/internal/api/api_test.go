package api

import (
	"bytes"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"benchdesk/internal/runner"
	"benchdesk/internal/store"
)

type testEnv struct {
	srv *httptest.Server
	st  *store.Store
	eng *runner.Engine
	dir string
}

func newEnv(t *testing.T, staticDir string) *testEnv {
	t.Helper()
	dir := t.TempDir()
	st, err := store.New(dir)
	if err != nil {
		t.Fatal(err)
	}
	eng := runner.New(st)
	srv := httptest.NewServer(New(st, eng, staticDir).Handler())
	t.Cleanup(srv.Close)
	return &testEnv{srv: srv, st: st, eng: eng, dir: dir}
}

func (e *testEnv) do(t *testing.T, method, path string, body any) *http.Response {
	t.Helper()
	var rd *strings.Reader
	if body != nil {
		data, err := json.Marshal(body)
		if err != nil {
			t.Fatal(err)
		}
		rd = strings.NewReader(string(data))
	} else {
		rd = strings.NewReader("")
	}
	req, err := http.NewRequest(method, e.srv.URL+path, rd)
	if err != nil {
		t.Fatal(err)
	}
	req.Header.Set("Content-Type", "application/json")
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	return resp
}

func decodeJSON(t *testing.T, resp *http.Response, v any) {
	t.Helper()
	defer resp.Body.Close()
	if err := json.NewDecoder(resp.Body).Decode(v); err != nil {
		t.Fatal(err)
	}
}

func mustSuite(t *testing.T, e *testEnv) string {
	t.Helper()
	resp := e.do(t, "POST", "/api/suites", map[string]any{
		"name": "S",
		"cases": []map[string]any{
			{"id": "c1", "prompt": "p1", "expected_substrings": []string{"x"}},
			{"id": "c2", "prompt": "p2"},
		},
	})
	if resp.StatusCode != http.StatusCreated {
		t.Fatalf("suite create: %d", resp.StatusCode)
	}
	var s store.Suite
	decodeJSON(t, resp, &s)
	return s.ID
}

func TestHealth(t *testing.T) {
	e := newEnv(t, "")
	resp := e.do(t, "GET", "/health", nil)
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		t.Fatalf("status %d", resp.StatusCode)
	}
	var h map[string]string
	decodeJSON(t, resp, &h)
	if h["status"] != "ok" || h["version"] != "1.0.0" {
		t.Fatalf("health: %+v", h)
	}
}

func TestSuiteCRUDAndDefaults(t *testing.T) {
	e := newEnv(t, "")
	resp := e.do(t, "POST", "/api/suites", map[string]any{
		"name":        " My Suite ",
		"description": "d",
		"cases": []map[string]any{
			{"id": "a", "prompt": "pa", "max_tokens": 0},
			{"id": "b", "prompt": "pb", "name": "", "category": "", "max_tokens": 32768},
		},
	})
	if resp.StatusCode != 201 {
		t.Fatalf("status %d", resp.StatusCode)
	}
	var s store.Suite
	decodeJSON(t, resp, &s)
	if s.ID == "" || s.CreatedAt.IsZero() {
		t.Fatalf("suite: %+v", s)
	}
	if s.Cases[0].Name != "a" || s.Cases[0].MaxTokens != 256 {
		t.Fatalf("case defaults: %+v", s.Cases[0])
	}
	if s.Cases[1].Name != "b" || s.Cases[1].Category != "general" {
		t.Fatalf("case defaults: %+v", s.Cases[1])
	}
	if s.Cases[1].ExpectedSubstrings == nil || len(s.Cases[1].ExpectedSubstrings) != 0 {
		t.Fatalf("expected_substrings default: %v", s.Cases[1].ExpectedSubstrings)
	}

	// GET by id.
	resp = e.do(t, "GET", "/api/suites/"+s.ID, nil)
	if resp.StatusCode != 200 {
		t.Fatalf("get: %d", resp.StatusCode)
	}
	resp.Body.Close()

	// List sorted desc.
	resp = e.do(t, "POST", "/api/suites", map[string]any{"name": "S2", "cases": []map[string]any{{"id": "x", "prompt": "px"}}})
	resp.Body.Close()
	resp = e.do(t, "GET", "/api/suites", nil)
	var list struct {
		Suites []store.Suite `json:"suites"`
	}
	decodeJSON(t, resp, &list)
	if len(list.Suites) != 2 || !list.Suites[0].CreatedAt.After(list.Suites[1].CreatedAt) && !list.Suites[0].CreatedAt.Equal(list.Suites[1].CreatedAt) {
		t.Fatalf("list: %+v", list.Suites)
	}

	// 404s.
	resp = e.do(t, "GET", "/api/suites/nope", nil)
	resp.Body.Close()
	if resp.StatusCode != 404 {
		t.Fatalf("get missing: %d", resp.StatusCode)
	}
	resp = e.do(t, "DELETE", "/api/suites/nope", nil)
	resp.Body.Close()
	if resp.StatusCode != 404 {
		t.Fatalf("delete missing: %d", resp.StatusCode)
	}
	resp = e.do(t, "DELETE", "/api/suites/"+s.ID, nil)
	resp.Body.Close()
	if resp.StatusCode != 204 {
		t.Fatalf("delete: %d", resp.StatusCode)
	}
	resp = e.do(t, "GET", "/api/suites/"+s.ID, nil)
	resp.Body.Close()
	if resp.StatusCode != 404 {
		t.Fatalf("get after delete: %d", resp.StatusCode)
	}
}

func TestSuiteValidation(t *testing.T) {
	e := newEnv(t, "")
	bad := []map[string]any{
		{"name": "", "cases": []map[string]any{{"id": "a", "prompt": "p"}}},
		{"name": "  ", "cases": []map[string]any{{"id": "a", "prompt": "p"}}},
		{"name": "S", "cases": []map[string]any{}},
		{"name": "S", "cases": []map[string]any{{"id": "", "prompt": "p"}}},
		{"name": "S", "cases": []map[string]any{{"id": "a", "prompt": ""}}},
		{"name": "S", "cases": []map[string]any{{"id": "a", "prompt": "p"}, {"id": "a", "prompt": "p2"}}},
		{"name": "S", "cases": []map[string]any{{"id": "a", "prompt": "p", "max_tokens": -1}}},
		{"name": "S", "cases": []map[string]any{{"id": "a", "prompt": "p", "max_tokens": 32769}}},
	}
	for i, body := range bad {
		resp := e.do(t, "POST", "/api/suites", body)
		resp.Body.Close()
		if resp.StatusCode != 400 {
			t.Fatalf("case %d: status %d", i, resp.StatusCode)
		}
	}
	// Invalid JSON.
	req, _ := http.NewRequest("POST", e.srv.URL+"/api/suites", bytes.NewReader([]byte("{oops")))
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	resp.Body.Close()
	if resp.StatusCode != 400 {
		t.Fatalf("invalid json: %d", resp.StatusCode)
	}
}

func TestRunAPIFlow(t *testing.T) {
	e := newEnv(t, "")
	// Mock OpenAI SSE upstream.
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/event-stream")
		fmt.Fprint(w, "data: {\"choices\":[{\"delta\":{\"content\":\"x hello world\"}}],\"usage\":{\"prompt_tokens\":3,\"completion_tokens\":2}}\n\n")
		fmt.Fprint(w, "data: [DONE]\n\n")
	}))
	defer upstream.Close()

	suiteID := mustSuite(t, e)

	// Validation: unknown suite -> 404.
	resp := e.do(t, "POST", "/api/runs", map[string]any{
		"suite_id": "nope", "label": "l", "base_url": "http://x", "model": "m",
	})
	resp.Body.Close()
	if resp.StatusCode != 404 {
		t.Fatalf("unknown suite: %d", resp.StatusCode)
	}
	// Validation: bad base_url -> 400.
	resp = e.do(t, "POST", "/api/runs", map[string]any{
		"suite_id": suiteID, "label": "l", "base_url": "x", "model": "m",
	})
	resp.Body.Close()
	if resp.StatusCode != 400 {
		t.Fatalf("bad base_url: %d", resp.StatusCode)
	}

	// Create run with api_key; ensure it is never echoed.
	resp = e.do(t, "POST", "/api/runs", map[string]any{
		"suite_id": suiteID, "label": "base_t06", "base_url": upstream.URL,
		"model": "qwen4-local", "api_key": "sk-secret-42", "temperature": 0.6,
	})
	if resp.StatusCode != 202 {
		t.Fatalf("create run: %d", resp.StatusCode)
	}
	var run store.Run
	decodeJSON(t, resp, &run)
	if run.ID == "" || run.Status != "queued" && run.Status != "running" {
		t.Fatalf("run: %+v", run)
	}

	// Wait for completion.
	deadline := time.Now().Add(10 * time.Second)
	for {
		r := e.st.GetRun(run.ID)
		if r != nil && r.Status == "completed" {
			break
		}
		if time.Now().After(deadline) {
			t.Fatal("run not completed")
		}
		time.Sleep(10 * time.Millisecond)
	}

	// GET run: api_key must not appear anywhere in the JSON.
	resp = e.do(t, "GET", "/api/runs/"+run.ID, nil)
	body := new(bytes.Buffer)
	body.ReadFrom(resp.Body)
	resp.Body.Close()
	if resp.StatusCode != 200 {
		t.Fatalf("get run: %d", resp.StatusCode)
	}
	if strings.Contains(body.String(), "sk-secret-42") || strings.Contains(body.String(), "api_key") {
		t.Fatalf("api key leaked: %s", body.String())
	}
	var got store.Run
	json.Unmarshal(body.Bytes(), &got)
	if got.Label != "base_t06" || got.Model != "qwen4-local" || got.Temperature != 0.6 {
		t.Fatalf("run: %+v", got)
	}
	if len(got.Results) != 2 {
		t.Fatalf("results: %d", len(got.Results))
	}
	for _, res := range got.Results {
		if res.Status != "ok" || !res.Passed {
			t.Fatalf("result: %+v", res)
		}
	}

	// Filters.
	resp = e.do(t, "GET", "/api/runs?suite_id="+suiteID, nil)
	var fl struct {
		Runs []store.Run `json:"runs"`
	}
	decodeJSON(t, resp, &fl)
	if len(fl.Runs) != 1 {
		t.Fatalf("filter by suite: %d", len(fl.Runs))
	}
	resp = e.do(t, "GET", "/api/runs?status=completed", nil)
	decodeJSON(t, resp, &fl)
	if len(fl.Runs) != 1 {
		t.Fatalf("filter by status: %d", len(fl.Runs))
	}
	resp = e.do(t, "GET", "/api/runs?status=running", nil)
	decodeJSON(t, resp, &fl)
	if len(fl.Runs) != 0 {
		t.Fatalf("filter by status running: %d", len(fl.Runs))
	}

	// Cancel finished run -> 409.
	resp = e.do(t, "POST", "/api/runs/"+run.ID+"/cancel", nil)
	resp.Body.Close()
	if resp.StatusCode != 409 {
		t.Fatalf("cancel finished: %d", resp.StatusCode)
	}
	// Cancel unknown -> 404.
	resp = e.do(t, "POST", "/api/runs/nope/cancel", nil)
	resp.Body.Close()
	if resp.StatusCode != 404 {
		t.Fatalf("cancel unknown: %d", resp.StatusCode)
	}
	// Delete active -> 409 (create a slow one).
	slow := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		time.Sleep(2 * time.Second)
	}))
	defer slow.Close()
	resp = e.do(t, "POST", "/api/runs", map[string]any{
		"suite_id": suiteID, "label": "slow", "base_url": slow.URL, "model": "m",
	})
	var slowRun store.Run
	decodeJSON(t, resp, &slowRun)
	resp = e.do(t, "DELETE", "/api/runs/"+slowRun.ID, nil)
	resp.Body.Close()
	if resp.StatusCode != 409 {
		t.Fatalf("delete active: %d", resp.StatusCode)
	}
	// Cancel it for real -> 200.
	resp = e.do(t, "POST", "/api/runs/"+slowRun.ID+"/cancel", nil)
	var canceled store.Run
	decodeJSON(t, resp, &canceled)
	if resp.StatusCode != 200 || canceled.Status != "canceled" {
		t.Fatalf("cancel: %d %+v", resp.StatusCode, canceled)
	}
	// Delete canceled -> 204, then 404.
	resp = e.do(t, "DELETE", "/api/runs/"+slowRun.ID, nil)
	resp.Body.Close()
	if resp.StatusCode != 204 {
		t.Fatalf("delete canceled: %d", resp.StatusCode)
	}
	resp = e.do(t, "DELETE", "/api/runs/"+slowRun.ID, nil)
	resp.Body.Close()
	if resp.StatusCode != 404 {
		t.Fatalf("delete missing: %d", resp.StatusCode)
	}
	// GET unknown run -> 404.
	resp = e.do(t, "GET", "/api/runs/nope", nil)
	resp.Body.Close()
	if resp.StatusCode != 404 {
		t.Fatalf("get unknown run: %d", resp.StatusCode)
	}
}

func TestCompare(t *testing.T) {
	e := newEnv(t, "")
	mkRun := func(id string, results ...store.CaseResult) {
		r := &store.Run{
			ID: id, Label: id, Model: "m", Temperature: 0.6, MinP: 0.01,
			Status: "completed", CreatedAt: time.Now().UTC(),
			Results: results,
		}
		r.Summary = store.Summarize(results, time.Second)
		_ = e.st.PutRun(r, false)
	}
	mkRun("run-base",
		store.CaseResult{CaseID: "c1", CaseName: "C1", Category: "code", Status: "ok", Passed: true, TTFTMs: 100, DecodeTPS: 10},
		store.CaseResult{CaseID: "c2", CaseName: "C2", Status: "ok", Passed: false, TTFTMs: 200, DecodeTPS: 20},
	)
	mkRun("run-cand",
		store.CaseResult{CaseID: "c1", CaseName: "C1", Category: "code", Status: "ok", Passed: false, TTFTMs: 50, DecodeTPS: 5},
		store.CaseResult{CaseID: "c2", CaseName: "C2", Status: "ok", Passed: true, TTFTMs: 100, DecodeTPS: 40},
		store.CaseResult{CaseID: "c3", CaseName: "C3", Status: "ok", Passed: true, TTFTMs: 10, DecodeTPS: 50},
	)

	// Missing params -> 400.
	resp := e.do(t, "GET", "/api/compare?base=run-base", nil)
	resp.Body.Close()
	if resp.StatusCode != 400 {
		t.Fatalf("missing cand: %d", resp.StatusCode)
	}
	resp = e.do(t, "GET", "/api/compare?cand=run-cand", nil)
	resp.Body.Close()
	if resp.StatusCode != 400 {
		t.Fatalf("missing base: %d", resp.StatusCode)
	}
	// Unknown -> 404.
	resp = e.do(t, "GET", "/api/compare?base=nope&cand=run-cand", nil)
	resp.Body.Close()
	if resp.StatusCode != 404 {
		t.Fatalf("unknown base: %d", resp.StatusCode)
	}

	resp = e.do(t, "GET", "/api/compare?base=run-base&cand=run-cand", nil)
	var cmp struct {
		BaseRun struct {
			ID string `json:"id"`
		} `json:"base_run"`
		CandRun struct {
			ID string `json:"id"`
		} `json:"cand_run"`
		Deltas struct {
			PassRateDelta     float64 `json:"pass_rate_delta"`
			TTFTP50DeltaMs    float64 `json:"ttft_p50_delta_ms"`
			TTFTP50Pct        float64 `json:"ttft_p50_pct"`
			DecodeTPSP50Delta float64 `json:"decode_tps_p50_delta"`
		} `json:"deltas"`
		Cases []struct {
			CaseID      string `json:"case_id"`
			Regression  bool   `json:"regression"`
			Improvement bool   `json:"improvement"`
		} `json:"cases"`
	}
	decodeJSON(t, resp, &cmp)
	if resp.StatusCode != 200 {
		t.Fatalf("compare: %d", resp.StatusCode)
	}
	// base pass_rate 0.5, cand 2/3.
	if d := cmp.Deltas.PassRateDelta; d < 0.16 || d > 0.17 {
		t.Fatalf("pass_rate_delta: %v", d)
	}
	// base ttft p50 over [100,200] = 150; cand over [10,50,100] = 50.
	if cmp.Deltas.TTFTP50DeltaMs != -100 {
		t.Fatalf("ttft delta: %v", cmp.Deltas.TTFTP50DeltaMs)
	}
	if d := cmp.Deltas.TTFTP50Pct; d > -66.6 || d < -66.7 {
		t.Fatalf("ttft pct: %v", d)
	}
	// base tps p50 over [10,20] = 15; cand over [5,40,50] = 40.
	if cmp.Deltas.DecodeTPSP50Delta != 25 {
		t.Fatalf("tps delta: %v", cmp.Deltas.DecodeTPSP50Delta)
	}
	// Union in base order + extra cand cases.
	if len(cmp.Cases) != 3 || cmp.Cases[0].CaseID != "c1" || cmp.Cases[1].CaseID != "c2" || cmp.Cases[2].CaseID != "c3" {
		t.Fatalf("cases order: %+v", cmp.Cases)
	}
	if !cmp.Cases[0].Regression { // base passed, cand failed
		t.Fatal("c1 should be regression")
	}
	if !cmp.Cases[1].Improvement { // base failed, cand passed
		t.Fatal("c2 should be improvement")
	}
	// c3 exists only in cand: base_passed=false, cand_passed=true -> improvement.
	if !cmp.Cases[2].Improvement || cmp.Cases[2].Regression {
		t.Fatal("c3 should be improvement (missing in base)")
	}
}

func TestExport(t *testing.T) {
	e := newEnv(t, "")
	r := &store.Run{
		ID: "run-exp", Label: "exp", Model: "m", Temperature: 0.7, MinP: 0.05,
		Status: "completed", CreatedAt: time.Now().UTC(),
		Results: []store.CaseResult{
			{CaseID: "c1", Status: "ok", Passed: true, TTFTMs: 12.5, DecodeTPS: 99.5},
		},
	}
	r.Summary = store.Summarize(r.Results, time.Second)
	_ = e.st.PutRun(r, false)

	// Default format = markdown.
	resp := e.do(t, "GET", "/api/runs/run-exp/export", nil)
	body := new(bytes.Buffer)
	body.ReadFrom(resp.Body)
	resp.Body.Close()
	if resp.StatusCode != 200 {
		t.Fatalf("export: %d", resp.StatusCode)
	}
	if ct := resp.Header.Get("Content-Type"); ct != "text/markdown; charset=utf-8" {
		t.Fatalf("content type: %s", ct)
	}
	md := body.String()
	for _, want := range []string{"exp", "m", "0.7", "pass_rate", "ttft_p50_ms", "decode_tps_p95", "| c1 |", "case_id"} {
		if !strings.Contains(md, want) {
			t.Fatalf("markdown missing %q:\n%s", want, md)
		}
	}

	// format=json.
	resp = e.do(t, "GET", "/api/runs/run-exp/export?format=json", nil)
	if resp.StatusCode != 200 || resp.Header.Get("Content-Type") != "application/json" {
		t.Fatalf("json export: %d %s", resp.StatusCode, resp.Header.Get("Content-Type"))
	}
	var got store.Run
	decodeJSON(t, resp, &got)
	if got.ID != "run-exp" {
		t.Fatalf("json export: %+v", got)
	}

	// Invalid format.
	resp = e.do(t, "GET", "/api/runs/run-exp/export?format=pdf", nil)
	resp.Body.Close()
	if resp.StatusCode != 400 {
		t.Fatalf("bad format: %d", resp.StatusCode)
	}
	// Unknown id.
	resp = e.do(t, "GET", "/api/runs/nope/export", nil)
	resp.Body.Close()
	if resp.StatusCode != 404 {
		t.Fatalf("unknown id: %d", resp.StatusCode)
	}
}

func TestStaticServing(t *testing.T) {
	staticDir := t.TempDir()
	os.WriteFile(filepath.Join(staticDir, "index.html"), []byte("<html>benchdesk</html>"), 0o644)
	e := newEnv(t, staticDir)

	resp := e.do(t, "GET", "/", nil)
	body := new(bytes.Buffer)
	body.ReadFrom(resp.Body)
	resp.Body.Close()
	if resp.StatusCode != 200 || !strings.Contains(body.String(), "benchdesk") {
		t.Fatalf("static root: %d %s", resp.StatusCode, body.String())
	}
	// /api/ routes never fall back to index.html.
	resp = e.do(t, "GET", "/api/suites", nil)
	resp.Body.Close()
	if resp.StatusCode != 200 {
		t.Fatalf("api suites: %d", resp.StatusCode)
	}
	if ct := resp.Header.Get("Content-Type"); !strings.Contains(ct, "application/json") {
		t.Fatalf("api content type: %s", ct)
	}
	// Unknown api route -> JSON 404, not index.html.
	resp = e.do(t, "GET", "/api/nope", nil)
	resp.Body.Close()
	if resp.StatusCode != 404 {
		t.Fatalf("unknown api: %d", resp.StatusCode)
	}
}

func TestUnknownAPIRouteReturnsJSON404(t *testing.T) {
	e := newEnv(t, "")
	resp := e.do(t, "GET", "/api/does-not-exist", nil)
	body := new(bytes.Buffer)
	body.ReadFrom(resp.Body)
	resp.Body.Close()
	if resp.StatusCode != 404 {
		t.Fatalf("status: %d", resp.StatusCode)
	}
	if ct := resp.Header.Get("Content-Type"); ct != "application/json" {
		t.Fatalf("content type: %q", ct)
	}
	var errBody map[string]string
	if err := json.Unmarshal(body.Bytes(), &errBody); err != nil {
		t.Fatalf("body is not JSON: %v (%s)", err, body.String())
	}
	if errBody["error"] != "not found" {
		t.Fatalf("body: %s", body.String())
	}
}

func TestRunPersistedAfterCompletion(t *testing.T) {
	e := newEnv(t, "")
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprint(w, "data: {\"choices\":[{\"delta\":{\"content\":\"x\"}}]}\n\ndata: [DONE]\n\n")
	}))
	defer upstream.Close()
	suiteID := mustSuite(t, e)
	resp := e.do(t, "POST", "/api/runs", map[string]any{
		"suite_id": suiteID, "label": "l", "base_url": upstream.URL, "model": "m",
	})
	var run store.Run
	decodeJSON(t, resp, &run)

	deadline := time.Now().Add(10 * time.Second)
	for e.st.GetRun(run.ID).Status != "completed" {
		if time.Now().After(deadline) {
			t.Fatal("not completed")
		}
		time.Sleep(10 * time.Millisecond)
	}
	// Run file exists on disk.
	if _, err := os.Stat(filepath.Join(e.dir, "runs", run.ID+".json")); err != nil {
		t.Fatalf("run not persisted: %v", err)
	}
}
