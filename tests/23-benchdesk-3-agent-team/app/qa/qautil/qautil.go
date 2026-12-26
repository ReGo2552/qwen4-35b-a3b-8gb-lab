// Package qautil contains shared helpers, API types and the contract
// percentile formula used by the BenchDesk black-box test suite.
package qautil

import (
	"bytes"
	"encoding/json"
	"io"
	"math"
	"net/http"
	"os"
	"sort"
	"strings"
	"testing"
	"time"

	"benchdesk-qa/mockllm"
)

// BaseURLFromEnv returns the trimmed BENCHDESK_URL or "" when unset.
func BaseURLFromEnv() string {
	return strings.TrimRight(strings.TrimSpace(os.Getenv("BENCHDESK_URL")), "/")
}

// RequireBaseURL returns BENCHDESK_URL or skips the test when it is not set.
func RequireBaseURL(t *testing.T) string {
	t.Helper()
	u := BaseURLFromEnv()
	if u == "" {
		t.Skip("BENCHDESK_URL not set")
	}
	return u
}

// --- API data model (contract v1.0) ---

// Case is a prompt suite case.
type Case struct {
	ID                 string   `json:"id"`
	Name               string   `json:"name,omitempty"`
	Category           string   `json:"category,omitempty"`
	Prompt             string   `json:"prompt"`
	SystemPrompt       string   `json:"system_prompt,omitempty"`
	MaxTokens          int      `json:"max_tokens,omitempty"`
	ExpectedSubstrings []string `json:"expected_substrings,omitempty"`
}

// Suite is a prompt suite.
type Suite struct {
	ID          string `json:"id"`
	Name        string `json:"name"`
	Description string `json:"description"`
	CreatedAt   string `json:"created_at"`
	Cases       []Case `json:"cases"`
}

// CaseResult is the outcome of running a single case.
type CaseResult struct {
	CaseID           string   `json:"case_id"`
	CaseName         string   `json:"case_name"`
	Category         string   `json:"category"`
	Status           string   `json:"status"`
	Passed           bool     `json:"passed"`
	TTFTMs           float64  `json:"ttft_ms"`
	TotalMs          float64  `json:"total_ms"`
	PromptTokens     int      `json:"prompt_tokens"`
	CompletionTokens int      `json:"completion_tokens"`
	DecodeTPS        float64  `json:"decode_tps"`
	OutputText       string   `json:"output_text"`
	MissingSubstrings []string `json:"missing_substrings"`
	Error            string   `json:"error"`
}

// RunSummary aggregates run metrics.
type RunSummary struct {
	TotalCases            int     `json:"total_cases"`
	CompletedCases        int     `json:"completed_cases"`
	PassedCases           int     `json:"passed_cases"`
	ErrorCases            int     `json:"error_cases"`
	PassRate              float64 `json:"pass_rate"`
	TTFTP50Ms             float64 `json:"ttft_p50_ms"`
	TTFTP95Ms             float64 `json:"ttft_p95_ms"`
	DecodeTPSP50          float64 `json:"decode_tps_p50"`
	DecodeTPSP95          float64 `json:"decode_tps_p95"`
	DecodeTPSMean         float64 `json:"decode_tps_mean"`
	TotalWallMs           float64 `json:"total_wall_ms"`
	TotalCompletionTokens int     `json:"total_completion_tokens"`
}

// Run is a benchmark run.
type Run struct {
	ID          string       `json:"id"`
	SuiteID     string       `json:"suite_id"`
	SuiteName   string       `json:"suite_name"`
	Label       string       `json:"label"`
	BaseURL     string       `json:"base_url"`
	Model       string       `json:"model"`
	Temperature float64      `json:"temperature"`
	MinP        float64      `json:"min_p"`
	Concurrency int          `json:"concurrency"`
	TimeoutSec  int          `json:"timeout_sec"`
	Status      string       `json:"status"`
	CreatedAt   string       `json:"created_at"`
	FinishedAt  string       `json:"finished_at"`
	Summary     RunSummary   `json:"summary"`
	Results     []CaseResult `json:"results"`
}

// RunRequest is the POST /api/runs body. Zero fields are omitted so the
// server applies its documented defaults.
type RunRequest struct {
	SuiteID     string  `json:"suite_id"`
	Label       string  `json:"label"`
	BaseURL     string  `json:"base_url"`
	Model       string  `json:"model"`
	APIKey      string  `json:"api_key,omitempty"`
	Temperature float64 `json:"temperature,omitempty"`
	MinP        float64 `json:"min_p,omitempty"`
	Concurrency int     `json:"concurrency,omitempty"`
	TimeoutSec  int     `json:"timeout_sec,omitempty"`
}

// CompareCase is one per-case entry in a /api/compare response.
type CompareCase struct {
	CaseID       string  `json:"case_id"`
	CaseName     string  `json:"case_name"`
	Category     string  `json:"category"`
	BaseStatus   string  `json:"base_status"`
	CandStatus   string  `json:"cand_status"`
	BasePassed   bool    `json:"base_passed"`
	CandPassed   bool    `json:"cand_passed"`
	Regression   bool    `json:"regression"`
	Improvement  bool    `json:"improvement"`
	BaseTTFTMs   float64 `json:"base_ttft_ms"`
	CandTTFTMs   float64 `json:"cand_ttft_ms"`
	BaseTPS      float64 `json:"base_tps"`
	CandTPS      float64 `json:"cand_tps"`
}

// Compare is the /api/compare response.
type Compare struct {
	BaseRun struct {
		ID          string     `json:"id"`
		Label       string     `json:"label"`
		Model       string     `json:"model"`
		Temperature float64    `json:"temperature"`
		MinP        float64    `json:"min_p"`
		Status      string     `json:"status"`
		Summary     RunSummary `json:"summary"`
	} `json:"base_run"`
	CandRun struct {
		ID          string     `json:"id"`
		Label       string     `json:"label"`
		Model       string     `json:"model"`
		Temperature float64    `json:"temperature"`
		MinP        float64    `json:"min_p"`
		Status      string     `json:"status"`
		Summary     RunSummary `json:"summary"`
	} `json:"cand_run"`
	Deltas struct {
		PassRateDelta      float64 `json:"pass_rate_delta"`
		TTFTP50DeltaMs     float64 `json:"ttft_p50_delta_ms"`
		TTFTP50Pct         float64 `json:"ttft_p50_pct"`
		DecodeTPSP50Delta  float64 `json:"decode_tps_p50_delta"`
		DecodeTPSP50Pct    float64 `json:"decode_tps_p50_pct"`
	} `json:"deltas"`
	Cases []CompareCase `json:"cases"`
}

// --- HTTP client ---

// Client is a small JSON-over-HTTP client for the BenchDesk API.
type Client struct {
	Base string
	HTTP *http.Client
}

// NewClient creates a client rooted at base (trailing "/" stripped).
func NewClient(base string) *Client {
	return &Client{
		Base: strings.TrimRight(base, "/"),
		HTTP: &http.Client{Timeout: 30 * time.Second},
	}
}

// Response bundles status code, content type and body.
type Response struct {
	Status      int
	ContentType string
	Body        []byte
}

// Do performs an HTTP request; in may be nil (no body) or pre-marshaled JSON.
func (c *Client) Do(method, path string, in []byte) (*Response, error) {
	var rdr io.Reader
	if in != nil {
		rdr = bytes.NewReader(in)
	}
	req, err := http.NewRequest(method, c.Base+path, rdr)
	if err != nil {
		return nil, err
	}
	if in != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	resp, err := c.HTTP.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	body, _ := io.ReadAll(resp.Body)
	return &Response{
		Status:      resp.StatusCode,
		ContentType: resp.Header.Get("Content-Type"),
		Body:        body,
	}, nil
}

// Get performs GET path.
func (c *Client) Get(path string) (*Response, error) { return c.Do(http.MethodGet, path, nil) }

// Delete performs DELETE path.
func (c *Client) Delete(path string) (*Response, error) { return c.Do(http.MethodDelete, path, nil) }

// PostJSON marshals in and POSTs it to path.
func (c *Client) PostJSON(path string, in any) (*Response, error) {
	b, err := json.Marshal(in)
	if err != nil {
		return nil, err
	}
	return c.Do(http.MethodPost, path, b)
}

// Decode unmarshals JSON data into out.
func Decode(data []byte, out any) error { return json.Unmarshal(data, out) }

// --- helpers ---

// PromptWith builds a prompt text plus a mock directive marker.
func PromptWith(text string, d mockllm.Directive) string {
	return strings.TrimSpace(text + " " + d.String())
}

// CreateSuite POSTs a suite and fails the test unless 201 is returned.
func CreateSuite(t *testing.T, c *Client, name string, cases []Case) Suite {
	t.Helper()
	body := map[string]any{"name": name, "cases": cases}
	resp, err := c.PostJSON("/api/suites", body)
	if err != nil {
		t.Fatalf("POST /api/suites: %v", err)
	}
	if resp.Status != http.StatusCreated {
		t.Fatalf("POST /api/suites: status %d, want 201, body: %s", resp.Status, resp.Body)
	}
	var s Suite
	if err := Decode(resp.Body, &s); err != nil {
		t.Fatalf("POST /api/suites: decode: %v (body: %s)", err, resp.Body)
	}
	if s.ID == "" {
		t.Fatalf("POST /api/suites: empty suite id (body: %s)", resp.Body)
	}
	return s
}

// CreateRun POSTs a run and fails the test unless 202 is returned.
func CreateRun(t *testing.T, c *Client, req RunRequest) Run {
	t.Helper()
	resp, err := c.PostJSON("/api/runs", req)
	if err != nil {
		t.Fatalf("POST /api/runs: %v", err)
	}
	if resp.Status != http.StatusAccepted {
		t.Fatalf("POST /api/runs: status %d, want 202, body: %s", resp.Status, resp.Body)
	}
	var r Run
	if err := Decode(resp.Body, &r); err != nil {
		t.Fatalf("POST /api/runs: decode: %v (body: %s)", err, resp.Body)
	}
	return r
}

// GetRun fetches a run by id and fails the test on non-200.
func GetRun(t *testing.T, c *Client, id string) Run {
	t.Helper()
	resp, err := c.Get("/api/runs/" + id)
	if err != nil {
		t.Fatalf("GET /api/runs/%s: %v", id, err)
	}
	if resp.Status != http.StatusOK {
		t.Fatalf("GET /api/runs/%s: status %d, want 200, body: %s", id, resp.Status, resp.Body)
	}
	var r Run
	if err := Decode(resp.Body, &r); err != nil {
		t.Fatalf("GET /api/runs/%s: decode: %v (body: %s)", id, err, resp.Body)
	}
	return r
}

// WaitForRun polls GET /api/runs/{id} until the run reaches a terminal
// status ("completed" or "canceled") or timeout elapses.
func WaitForRun(t *testing.T, c *Client, id string, timeout time.Duration) Run {
	t.Helper()
	deadline := time.Now().Add(timeout)
	for {
		r := GetRun(t, c, id)
		if r.Status == "completed" || r.Status == "canceled" {
			return r
		}
		if time.Now().After(deadline) {
			t.Fatalf("run %s did not reach a terminal status within %s (status %q)", id, timeout, r.Status)
		}
		time.Sleep(100 * time.Millisecond)
	}
}

// Percentile implements the exact contract percentile formula (linear
// interpolation over ascending-sorted values), computed over a copy of vals.
func Percentile(vals []float64, q float64) float64 {
	n := len(vals)
	if n == 0 {
		return 0
	}
	if n == 1 {
		return vals[0]
	}
	sorted := append([]float64(nil), vals...)
	sort.Float64s(sorted)
	pos := q * float64(n-1)
	lo := int(math.Floor(pos))
	hi := int(math.Ceil(pos))
	return sorted[lo] + (pos-float64(lo))*(sorted[hi]-sorted[lo])
}

// DecodeTPS reimplements the contract decode_tps formula.
func DecodeTPS(completionTokens int, ttftMs, totalMs float64) float64 {
	if completionTokens == 0 {
		return 0
	}
	genMs := totalMs - ttftMs
	if genMs > 1.0 {
		return float64(completionTokens) / (genMs / 1000.0)
	}
	if totalMs > 0 {
		return float64(completionTokens) / (totalMs / 1000.0)
	}
	return 0
}

// AssertClose fails the test if |got-want| > tol.
func AssertClose(t *testing.T, what string, got, want, tol float64) {
	t.Helper()
	if math.Abs(got-want) > tol {
		t.Errorf("%s: got %v, want %v (tol %v)", what, got, want, tol)
	}
}

// ErrorJSON reports whether body is {"error": "..."} shaped JSON.
func ErrorJSON(body []byte) (string, bool) {
	var v struct {
		Error string `json:"error"`
	}
	if err := json.Unmarshal(body, &v); err != nil {
		return "", false
	}
	if v.Error == "" {
		return "", false
	}
	return v.Error, true
}

