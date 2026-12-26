package qa

import (
	"fmt"
	"net/http"
	"sync"
	"testing"
	"time"

	"benchdesk-qa/mockllm"
	"benchdesk-qa/qautil"
)

// TestConcurrencyLimit verifies that concurrency=3 really parallelizes
// (>1 simultaneous in-flight requests) but never exceeds the limit.
func TestConcurrencyLimit(t *testing.T) {
	c := newTestClient(t)

	// 6 cases, each ~750ms of chunked streaming (3 chunks, 250ms pauses).
	var cases []qautil.Case
	for i := 0; i < 6; i++ {
		cases = append(cases, qautil.Case{
			ID:     fmt.Sprintf("conc_case_%d", i),
			Name:   fmt.Sprintf("conc case %d", i),
			Prompt: qautil.PromptWith("parallel", mockllm.Directive{TTFT: 0, Chunk: 250, Tokens: 3}),
		})
	}
	s := qautil.CreateSuite(t, c, "QA Concurrency", cases)
	defer c.Delete("/api/suites/" + s.ID)

	mock := mockllm.New()
	defer mock.Close()
	mock.ResetCounters()

	run := qautil.CreateRun(t, c, qautil.RunRequest{
		SuiteID:     s.ID,
		Label:       "qa-concurrency",
		BaseURL:     mock.URL(),
		Model:       "qa-model",
		Concurrency: 3,
		TimeoutSec:  60,
	})
	r := qautil.WaitForRun(t, c, run.ID, 120*time.Second)

	if r.Status != "completed" {
		t.Fatalf("run status = %q, want completed", r.Status)
	}
	if r.Concurrency != 3 {
		t.Fatalf("run.concurrency = %d, want 3", r.Concurrency)
	}
	for _, res := range r.Results {
		if res.Status != "ok" {
			t.Errorf("case %q: status %q, err %q", res.CaseID, res.Status, res.Error)
		}
	}

	peak := mock.MaxInFlight()
	if peak < 2 {
		t.Errorf("peak in-flight = %d, want >= 2 (concurrency=3 must really parallelize)", peak)
	}
	if peak > 3 {
		t.Errorf("peak in-flight = %d, want <= 3 (concurrency limit violated!)", peak)
	}
	if n := len(mock.Requests()); n != 6 {
		t.Errorf("mock received %d requests, want 6", n)
	}
}

// TestParallelRunsNoRaces hammers the server with 3 concurrent runs plus
// concurrent list/compare reads: no panics, no 5xx, correct statuses.
func TestParallelRunsNoRaces(t *testing.T) {
	c := newTestClient(t)

	// Pre-create two small completed runs used as compare endpoints.
	s1 := qautil.CreateSuite(t, c, "QA Race Base", []qautil.Case{{
		ID: "c1", Prompt: qautil.PromptWith("p", mockllm.DefaultDirective()),
	}})
	defer c.Delete("/api/suites/" + s1.ID)
	s2 := qautil.CreateSuite(t, c, "QA Race Cand", []qautil.Case{{
		ID: "c1", Prompt: qautil.PromptWith("p", mockllm.DefaultDirective()),
	}})
	defer c.Delete("/api/suites/" + s2.ID)
	mock := mockllm.New()
	defer mock.Close()

	baseRun := qautil.CreateRun(t, c, qautil.RunRequest{SuiteID: s1.ID, Label: "race-base", BaseURL: mock.URL(), Model: "m"})
	qautil.WaitForRun(t, c, baseRun.ID, 60*time.Second)
	candRun := qautil.CreateRun(t, c, qautil.RunRequest{SuiteID: s2.ID, Label: "race-cand", BaseURL: mock.URL(), Model: "m"})
	qautil.WaitForRun(t, c, candRun.ID, 60*time.Second)

	// Suite for the concurrent runs.
	var cases []qautil.Case
	for i := 0; i < 3; i++ {
		cases = append(cases, qautil.Case{
			ID:     fmt.Sprintf("c%d", i),
			Prompt: qautil.PromptWith("p", mockllm.Directive{Chunk: 50, Tokens: 2}),
		})
	}
	s3 := qautil.CreateSuite(t, c, "QA Race Parallel", cases)
	defer c.Delete("/api/suites/" + s3.ID)

	const workers = 3
	var mu sync.Mutex
	var problems []string
	recordErr := func(format string, args ...any) {
		mu.Lock()
		problems = append(problems, fmt.Sprintf(format, args...))
		mu.Unlock()
	}

	var runsWG, readersWG sync.WaitGroup
	stop := make(chan struct{})

	// Concurrent readers: list + compare, until the runs are done.
	for _, path := range []string{
		"/api/runs",
		"/api/compare?base=" + baseRun.ID + "&cand=" + candRun.ID,
	} {
		readersWG.Add(1)
		go func(path string) {
			defer readersWG.Done()
			for {
				select {
				case <-stop:
					return
				default:
				}
				resp, err := c.Get(path)
				if err != nil {
					recordErr("GET %s: %v", path, err)
					return
				}
				if resp.Status != http.StatusOK {
					recordErr("GET %s: status %d, want 200", path, resp.Status)
					return
				}
				time.Sleep(20 * time.Millisecond)
			}
		}(path)
	}

	// 3 concurrent run creators.
	for i := 0; i < workers; i++ {
		runsWG.Add(1)
		go func(i int) {
			defer runsWG.Done()
			run := qautil.CreateRun(t, c, qautil.RunRequest{
				SuiteID: s3.ID, Label: fmt.Sprintf("race-%d", i), BaseURL: mock.URL(), Model: "m",
			})
			r := qautil.WaitForRun(t, c, run.ID, 120*time.Second)
			if r.Status != "completed" {
				recordErr("run %d status = %q, want completed", i, r.Status)
			}
		}(i)
	}

	runsWG.Wait()
	close(stop)
	readersWG.Wait()

	if len(problems) > 0 {
		for _, p := range problems {
			t.Error(p)
		}
	}
}
