package qa

import (
	"net/http"
	"strings"
	"testing"
	"time"

	"benchdesk-qa/mockllm"
	"benchdesk-qa/qautil"
)

// TestFaultToleranceSuite mixes healthy and broken scenarios in one suite:
// the run must complete, valid cases must be "ok", broken ones "error",
// without taking down the server or other cases.
func TestFaultToleranceSuite(t *testing.T) {
	c := newTestClient(t)
	cases := []qautil.Case{
		{ID: "f1_ok", Prompt: qautil.PromptWith("ok", mockllm.Directive{TTFT: 20, Chunk: 5, Tokens: 4})},
		{ID: "f2_reasoning", Prompt: qautil.PromptWith("reasoning", mockllm.Directive{TTFT: 10, Chunk: 5, Tokens: 3, Reasoning: 2})},
		{ID: "f3_nostream", Prompt: qautil.PromptWith("nostream", mockllm.Directive{Scenario: "nostream"})},
		{ID: "f4_broken_sse", Prompt: qautil.PromptWith("broken", mockllm.Directive{Scenario: "broken", Tokens: 4})},
		{ID: "f5_http500", Prompt: qautil.PromptWith("500", mockllm.Directive{Scenario: "error500"})},
		{ID: "f6_timeout", Prompt: qautil.PromptWith("hang", mockllm.Directive{Scenario: "hanging"})},
	}
	s := qautil.CreateSuite(t, c, "QA Fault Tolerance", cases)
	defer c.Delete("/api/suites/" + s.ID)

	mock := mockllm.New()
	defer mock.Close()

	run := qautil.CreateRun(t, c, qautil.RunRequest{
		SuiteID:     s.ID,
		Label:       "qa-faults",
		BaseURL:     mock.URL(),
		Model:       "qa-model",
		Concurrency: 2,
		TimeoutSec:  2,
	})
	r := qautil.WaitForRun(t, c, run.ID, 60*time.Second)

	if r.Status != "completed" {
		t.Fatalf("run status = %q, want completed", r.Status)
	}
	if len(r.Results) != 6 {
		t.Fatalf("results len = %d, want 6", len(r.Results))
	}
	byID := map[string]qautil.CaseResult{}
	for _, res := range r.Results {
		byID[res.CaseID] = res
	}

	for _, id := range []string{"f1_ok", "f2_reasoning", "f3_nostream"} {
		if res := byID[id]; res.Status != "ok" || !res.Passed {
			t.Errorf("%s: status=%q passed=%v err=%q, want ok/passed", id, res.Status, res.Passed, res.Error)
		}
	}
	for _, id := range []string{"f4_broken_sse", "f5_http500", "f6_timeout"} {
		res := byID[id]
		if res.Status != "error" || res.Passed {
			t.Errorf("%s: status=%q passed=%v, want error/false", id, res.Status, res.Passed)
		}
		if res.Error == "" {
			t.Errorf("%s: error message must be non-empty", id)
		}
	}

	// Server still healthy after the fault suite.
	resp, err := c.Get("/health")
	if err != nil {
		t.Fatalf("GET /health after faults: %v", err)
	}
	if resp.Status != http.StatusOK {
		t.Fatalf("health after faults: status %d", resp.Status)
	}
}

// TestCancelAndDelete covers cancel semantics (200/409) and delete
// semantics (409 on active, 204 on finished, 404 afterwards).
func TestCancelAndDelete(t *testing.T) {
	c := newTestClient(t)
	s := qautil.CreateSuite(t, c, "QA Cancel", []qautil.Case{
		{ID: "hang", Prompt: qautil.PromptWith("hang", mockllm.Directive{Scenario: "hanging"})},
		{ID: "hang2", Prompt: qautil.PromptWith("hang2", mockllm.Directive{Scenario: "hanging"})},
	})
	defer c.Delete("/api/suites/" + s.ID)
	mock := mockllm.New()
	defer mock.Close()

	// --- cancel an active run ---
	run := qautil.CreateRun(t, c, qautil.RunRequest{
		SuiteID: s.ID, Label: "qa-cancel", BaseURL: mock.URL(), Model: "m", TimeoutSec: 60,
	})
	time.Sleep(300 * time.Millisecond) // let it reach "running"

	resp, err := c.Do(http.MethodPost, "/api/runs/"+run.ID+"/cancel", nil)
	if err != nil {
		t.Fatalf("cancel: %v", err)
	}
	if resp.Status != http.StatusOK {
		t.Fatalf("cancel status %d, want 200 (body: %s)", resp.Status, resp.Body)
	}
	var canceled qautil.Run
	if err := qautil.Decode(resp.Body, &canceled); err != nil {
		t.Fatalf("cancel decode: %v (body: %s)", err, resp.Body)
	}
	if canceled.Status != "canceled" {
		t.Fatalf("cancel status field = %q, want canceled", canceled.Status)
	}

	// Repeated cancel -> 409.
	resp, err = c.Do(http.MethodPost, "/api/runs/"+run.ID+"/cancel", nil)
	if err != nil {
		t.Fatalf("re-cancel: %v", err)
	}
	if resp.Status != http.StatusConflict {
		t.Fatalf("re-cancel status %d, want 409 (body: %s)", resp.Status, resp.Body)
	}

	// --- delete an active run -> 409 ---
	run2 := qautil.CreateRun(t, c, qautil.RunRequest{
		SuiteID: s.ID, Label: "qa-active-delete", BaseURL: mock.URL(), Model: "m", TimeoutSec: 60,
	})
	time.Sleep(200 * time.Millisecond)
	resp, err = c.Delete("/api/runs/" + run2.ID)
	if err != nil {
		t.Fatalf("delete active: %v", err)
	}
	if resp.Status != http.StatusConflict {
		t.Fatalf("delete active status %d, want 409 (body: %s)", resp.Status, resp.Body)
	}
	// cleanup: cancel it
	if resp, err := c.Do(http.MethodPost, "/api/runs/"+run2.ID+"/cancel", nil); err != nil || resp.Status != 200 {
		t.Fatalf("cleanup cancel: status %d err %v", resp.Status, err)
	}

	// --- delete a finished run -> 204, then 404 ---
	resp, err = c.Delete("/api/runs/" + run.ID)
	if err != nil {
		t.Fatalf("delete canceled: %v", err)
	}
	if resp.Status != http.StatusNoContent {
		t.Fatalf("delete canceled status %d, want 204", resp.Status)
	}
	resp, err = c.Get("/api/runs/" + run.ID)
	if err != nil {
		t.Fatalf("get deleted: %v", err)
	}
	if resp.Status != http.StatusNotFound {
		t.Fatalf("get deleted status %d, want 404", resp.Status)
	}
	if _, ok := qautil.ErrorJSON(resp.Body); !ok {
		t.Fatalf("404 body not {\"error\":...}: %s", resp.Body)
	}
	// Cancel of deleted run -> 404.
	resp, err = c.Do(http.MethodPost, "/api/runs/"+run.ID+"/cancel", nil)
	if err != nil {
		t.Fatalf("%v", err)
	}
	if resp.Status != http.StatusNotFound {
		t.Fatalf("cancel deleted status %d, want 404", resp.Status)
	}
}

// TestSnapshotIsolation: deleting the suite after a run finished must not
// break GET /api/runs/{id} or /export.
func TestSnapshotIsolation(t *testing.T) {
	c := newTestClient(t)
	s := qautil.CreateSuite(t, c, "QA Snapshot", []qautil.Case{{
		ID:                 "c1",
		Name:               "snap",
		Prompt:             qautil.PromptWith("p", mockllm.Directive{Tokens: 3}),
		ExpectedSubstrings: []string{"tok1"},
	}})
	mock := mockllm.New()
	defer mock.Close()

	run := qautil.CreateRun(t, c, qautil.RunRequest{
		SuiteID: s.ID, Label: "qa-snapshot", BaseURL: mock.URL(), Model: "m",
	})
	r := qautil.WaitForRun(t, c, run.ID, 30*time.Second)
	if r.Status != "completed" {
		t.Fatalf("status %q", r.Status)
	}

	// Delete the suite while the run exists.
	resp, err := c.Delete("/api/suites/" + s.ID)
	if err != nil {
		t.Fatalf("delete suite: %v", err)
	}
	if resp.Status != http.StatusNoContent {
		t.Fatalf("delete suite status %d, want 204", resp.Status)
	}

	// Run must still be readable with its snapshot data.
	got := qautil.GetRun(t, c, run.ID)
	if got.SuiteName != "QA Snapshot" {
		t.Errorf("suite_name = %q, want %q", got.SuiteName, "QA Snapshot")
	}
	if got.SuiteID != s.ID {
		t.Errorf("suite_id = %q, want %q", got.SuiteID, s.ID)
	}
	if len(got.Results) != 1 || got.Results[0].CaseID != "c1" {
		t.Errorf("results broken after suite deletion: %+v", got.Results)
	}

	// Export must still work.
	resp, err = c.Get("/api/runs/" + run.ID + "/export?format=markdown")
	if err != nil {
		t.Fatalf("export after suite delete: %v", err)
	}
	if resp.Status != http.StatusOK {
		t.Fatalf("export status %d, want 200 (body: %s)", resp.Status, resp.Body)
	}
}

// TestCompareAB builds two runs where the candidate is better overall
// (pass_rate, ttft, decode_tps) but regresses on case X and improves on
// case Y, then checks the exact compare math.
func TestCompareAB(t *testing.T) {
	c := newTestClient(t)
	// Base run: A ok, B ok, C fail (missing substring), D fail.
	baseCases := []qautil.Case{
		{ID: "A_both", Prompt: qautil.PromptWith("A", mockllm.Directive{TTFT: 100, Chunk: 100, Tokens: 10})},
		{ID: "B_regress", Prompt: qautil.PromptWith("B", mockllm.Directive{TTFT: 100, Chunk: 100, Tokens: 10})},
		{ID: "C_improve", Prompt: qautil.PromptWith("C", mockllm.Directive{TTFT: 100, Chunk: 100, Tokens: 10}), ExpectedSubstrings: []string{"definitely-missing-c"}},
		{ID: "D_improve", Prompt: qautil.PromptWith("D", mockllm.Directive{TTFT: 100, Chunk: 100, Tokens: 10}), ExpectedSubstrings: []string{"definitely-missing-d"}},
	}
	candCases := []qautil.Case{
		{ID: "A_both", Prompt: qautil.PromptWith("A", mockllm.Directive{TTFT: 10, Chunk: 20, Tokens: 10})},
		{ID: "B_regress", Prompt: qautil.PromptWith("B", mockllm.Directive{TTFT: 10, Chunk: 20, Tokens: 10}), ExpectedSubstrings: []string{"definitely-missing-b"}},
		{ID: "C_improve", Prompt: qautil.PromptWith("C", mockllm.Directive{TTFT: 10, Chunk: 20, Tokens: 10})},
		{ID: "D_improve", Prompt: qautil.PromptWith("D", mockllm.Directive{TTFT: 10, Chunk: 20, Tokens: 10})},
	}
	sb := qautil.CreateSuite(t, c, "QA Compare Base", baseCases)
	defer c.Delete("/api/suites/" + sb.ID)
	sc := qautil.CreateSuite(t, c, "QA Compare Cand", candCases)
	defer c.Delete("/api/suites/" + sc.ID)

	mock := mockllm.New()
	defer mock.Close()

	baseRun := qautil.CreateRun(t, c, qautil.RunRequest{SuiteID: sb.ID, Label: "cmp-base", BaseURL: mock.URL(), Model: "m"})
	qautil.WaitForRun(t, c, baseRun.ID, 120*time.Second)
	candRun := qautil.CreateRun(t, c, qautil.RunRequest{SuiteID: sc.ID, Label: "cmp-cand", BaseURL: mock.URL(), Model: "m"})
	qautil.WaitForRun(t, c, candRun.ID, 120*time.Second)

	// Validation first.
	resp, err := c.Get("/api/compare")
	if err != nil {
		t.Fatalf("%v", err)
	}
	if resp.Status != http.StatusBadRequest {
		t.Errorf("compare without params: status %d, want 400", resp.Status)
	}
	resp, err = c.Get("/api/compare?base=" + baseRun.ID)
	if err != nil {
		t.Fatalf("%v", err)
	}
	if resp.Status != http.StatusBadRequest {
		t.Errorf("compare missing cand: status %d, want 400", resp.Status)
	}
	resp, err = c.Get("/api/compare?base=run-nope&cand=" + candRun.ID)
	if err != nil {
		t.Fatalf("%v", err)
	}
	if resp.Status != http.StatusNotFound {
		t.Errorf("compare unknown base: status %d, want 404", resp.Status)
	}

	// Real compare.
	resp, err = c.Get("/api/compare?base=" + baseRun.ID + "&cand=" + candRun.ID)
	if err != nil {
		t.Fatalf("%v", err)
	}
	if resp.Status != http.StatusOK {
		t.Fatalf("compare status %d, want 200 (body: %s)", resp.Status, resp.Body)
	}
	var cmp qautil.Compare
	if err := qautil.Decode(resp.Body, &cmp); err != nil {
		t.Fatalf("compare decode: %v (body: %s)", err, resp.Body)
	}
	if cmp.BaseRun.ID != baseRun.ID || cmp.CandRun.ID != candRun.ID {
		t.Fatalf("compare run ids mismatch: %+v", cmp)
	}

	// pass_rate: base 2/4 = 0.5, cand 3/4 = 0.75 -> delta +0.25.
	qautil.AssertClose(t, "base pass_rate", cmp.BaseRun.Summary.PassRate, 0.5, 1e-9)
	qautil.AssertClose(t, "cand pass_rate", cmp.CandRun.Summary.PassRate, 0.75, 1e-9)
	qautil.AssertClose(t, "pass_rate_delta", cmp.Deltas.PassRateDelta, 0.25, 1e-9)

	// ttft: cand much faster -> negative delta.
	if cmp.Deltas.TTFTP50DeltaMs >= 0 {
		t.Errorf("ttft_p50_delta_ms = %v, want < 0 (cand is faster)", cmp.Deltas.TTFTP50DeltaMs)
	}
	wantPct := 0.0
	if b := cmp.BaseRun.Summary.TTFTP50Ms; b != 0 {
		wantPct = (cmp.CandRun.Summary.TTFTP50Ms - b) / b * 100.0
	}
	qautil.AssertClose(t, "ttft_p50_pct", cmp.Deltas.TTFTP50Pct, wantPct, 0.01)

	// decode_tps: cand chunks are 5x faster -> positive delta.
	if cmp.Deltas.DecodeTPSP50Delta <= 0 {
		t.Errorf("decode_tps_p50_delta = %v, want > 0 (cand decodes faster)", cmp.Deltas.DecodeTPSP50Delta)
	}
	wantTPSPct := 0.0
	if b := cmp.BaseRun.Summary.DecodeTPSP50; b != 0 {
		wantTPSPct = (cmp.CandRun.Summary.DecodeTPSP50 - b) / b * 100.0
	}
	qautil.AssertClose(t, "decode_tps_p50_pct", cmp.Deltas.DecodeTPSP50Pct, wantTPSPct, 0.01)

	// Per-case flags: union in base order.
	if len(cmp.Cases) != 4 {
		t.Fatalf("compare cases len = %d, want 4", len(cmp.Cases))
	}
	byID := map[string]qautil.CompareCase{}
	for i, cc := range cmp.Cases {
		want := []string{"A_both", "B_regress", "C_improve", "D_improve"}[i]
		if cc.CaseID != want {
			t.Fatalf("cases[%d].case_id = %q, want %q", i, cc.CaseID, want)
		}
		byID[cc.CaseID] = cc
	}
	if !byID["B_regress"].Regression {
		t.Errorf("B_regress: regression = false, want true")
	}
	if byID["B_regress"].Improvement {
		t.Errorf("B_regress: improvement = true, want false")
	}
	if !byID["C_improve"].Improvement || byID["C_improve"].Regression {
		t.Errorf("C_improve: improvement=%v regression=%v, want true/false", byID["C_improve"].Improvement, byID["C_improve"].Regression)
	}
	if !byID["D_improve"].Improvement {
		t.Errorf("D_improve: improvement = false, want true")
	}
	if byID["A_both"].Regression || byID["A_both"].Improvement {
		t.Errorf("A_both: flags = reg/%v imp/%v, want false/false", byID["A_both"].Regression, byID["A_both"].Improvement)
	}
}

func TestExport(t *testing.T) {
	c := newTestClient(t)
	s := qautil.CreateSuite(t, c, "QA Export", []qautil.Case{{
		ID:                 "exp1",
		Name:               "Export Case",
		Prompt:             qautil.PromptWith("p", mockllm.Directive{Tokens: 3}),
		ExpectedSubstrings: []string{"tok0"},
	}})
	defer c.Delete("/api/suites/" + s.ID)
	mock := mockllm.New()
	defer mock.Close()

	run := qautil.CreateRun(t, c, qautil.RunRequest{
		SuiteID: s.ID, Label: "qa-export-label", BaseURL: mock.URL(), Model: "qa-export-model",
		Temperature: 0.7, MinP: 0.05,
	})
	r := qautil.WaitForRun(t, c, run.ID, 30*time.Second)
	if r.Status != "completed" {
		t.Fatalf("status %q", r.Status)
	}

	// markdown (explicit)
	resp, err := c.Get("/api/runs/" + run.ID + "/export?format=markdown")
	if err != nil {
		t.Fatalf("%v", err)
	}
	if resp.Status != http.StatusOK {
		t.Fatalf("markdown export status %d", resp.Status)
	}
	if ct := resp.ContentType; !strings.HasPrefix(ct, "text/markdown") {
		t.Errorf("markdown content-type = %q", ct)
	}
	md := string(resp.Body)
	for _, want := range []string{"qa-export-label", "qa-export-model", "pass_rate", "ttft_p50_ms", "ttft_p95_ms", "decode_tps_p50", "decode_tps_p95", "exp1"} {
		if !strings.Contains(md, want) {
			t.Errorf("markdown export missing %q", want)
		}
	}
	if !strings.Contains(md, "|") {
		t.Errorf("markdown export lacks a table:\n%s", md)
	}

	// default format == markdown
	resp, err = c.Get("/api/runs/" + run.ID + "/export")
	if err != nil {
		t.Fatalf("%v", err)
	}
	if resp.Status != http.StatusOK || !strings.HasPrefix(resp.ContentType, "text/markdown") {
		t.Fatalf("default export: status %d ct %q", resp.Status, resp.ContentType)
	}

	// json
	resp, err = c.Get("/api/runs/" + run.ID + "/export?format=json")
	if err != nil {
		t.Fatalf("%v", err)
	}
	if resp.Status != http.StatusOK {
		t.Fatalf("json export status %d", resp.Status)
	}
	if ct := resp.ContentType; !strings.HasPrefix(ct, "application/json") {
		t.Errorf("json content-type = %q", ct)
	}
	var exported qautil.Run
	if err := qautil.Decode(resp.Body, &exported); err != nil {
		t.Fatalf("json export decode: %v", err)
	}
	if exported.ID != run.ID || exported.Label != "qa-export-label" {
		t.Errorf("exported run mismatch: %+v", exported)
	}

	// invalid format
	resp, err = c.Get("/api/runs/" + run.ID + "/export?format=xml")
	if err != nil {
		t.Fatalf("%v", err)
	}
	if resp.Status != http.StatusBadRequest {
		t.Errorf("format=xml status %d, want 400", resp.Status)
	}

	// unknown id
	resp, err = c.Get("/api/runs/run-nope/export?format=json")
	if err != nil {
		t.Fatalf("%v", err)
	}
	if resp.Status != http.StatusNotFound {
		t.Errorf("export unknown id status %d, want 404", resp.Status)
	}
}

// TestStaticRouting checks API routes never fall back to index.html and
// that "/" behaves sanely (200 text/html when --static is enabled).
func TestStaticRouting(t *testing.T) {
	c := newTestClient(t)

	resp, err := c.Get("/api/does-not-exist")
	if err != nil {
		t.Fatalf("%v", err)
	}
	if resp.Status != http.StatusNotFound {
		t.Fatalf("GET /api/does-not-exist status %d, want 404", resp.Status)
	}
	if ct := resp.ContentType; !strings.HasPrefix(ct, "application/json") {
		t.Errorf("api 404 content-type = %q, want application/json (index.html fallback?)", ct)
	}
	if body := strings.TrimSpace(string(resp.Body)); strings.HasPrefix(body, "<") {
		t.Errorf("api 404 returned HTML: %s", body)
	}
	if _, ok := qautil.ErrorJSON(resp.Body); !ok {
		t.Errorf("api 404 body not {\"error\":...}: %s", resp.Body)
	}

	// "/" — the server may or may not run with --static; if it serves
	// anything, it must be HTML.
	resp, err = c.Get("/")
	if err != nil {
		t.Fatalf("GET /: %v", err)
	}
	switch resp.Status {
	case http.StatusOK:
		if ct := resp.ContentType; !strings.Contains(ct, "text/html") {
			t.Errorf("GET / status 200 but content-type = %q, want text/html", ct)
		}
	case http.StatusNotFound:
		t.Log("GET / -> 404 (server likely started without --static)")
	default:
		t.Errorf("GET / status %d, want 200 or 404", resp.Status)
	}
}