package store

import (
	"math"
	"testing"
	"time"
)

func approx(t *testing.T, got, want float64) {
	t.Helper()
	if math.Abs(got-want) > 1e-9 {
		t.Fatalf("got %v, want %v", got, want)
	}
}

func TestPercentileFormula(t *testing.T) {
	// Exact contract formula: pos = q*(n-1), linear interpolation.
	v := []float64{10, 20, 30, 40}
	// p50: pos = 0.5*3 = 1.5 -> 20 + 0.5*(30-20) = 25
	approx(t, Percentile(v, 0.50), 25)
	// p95: pos = 0.95*3 = 2.85 -> 30 + 0.85*(40-30) = 38.5
	approx(t, Percentile(v, 0.95), 38.5)

	// Input must not be mutated / must be sorted internally.
	unsorted := []float64{40, 10, 30, 20}
	approx(t, Percentile(unsorted, 0.50), 25)
	approx(t, Percentile(unsorted, 0.95), 38.5)

	// Edge cases.
	approx(t, Percentile(nil, 0.5), 0)
	approx(t, Percentile([]float64{}, 0.95), 0)
	approx(t, Percentile([]float64{7}, 0.5), 7)
	approx(t, Percentile([]float64{7}, 0.95), 7)

	// Exact hits: q=0 -> first, q=1 -> last.
	approx(t, Percentile(v, 0), 10)
	approx(t, Percentile(v, 1), 40)
}

func TestSummarize(t *testing.T) {
	results := []CaseResult{
		{CaseID: "a", Status: "ok", Passed: true, TTFTMs: 100, DecodeTPS: 10, CompletionTokens: 50},
		{CaseID: "b", Status: "ok", Passed: false, TTFTMs: 200, DecodeTPS: 20, CompletionTokens: 60},
		{CaseID: "c", Status: "error", Passed: false, CompletionTokens: 0},
		{CaseID: "d", Status: "canceled", Passed: false},
	}
	sum := Summarize(results, 3500*time.Millisecond)

	if sum.TotalCases != 4 {
		t.Fatalf("total: %d", sum.TotalCases)
	}
	if sum.CompletedCases != 3 { // everything except canceled
		t.Fatalf("completed: %d", sum.CompletedCases)
	}
	if sum.PassedCases != 1 {
		t.Fatalf("passed: %d", sum.PassedCases)
	}
	if sum.ErrorCases != 1 {
		t.Fatalf("errors: %d", sum.ErrorCases)
	}
	approx(t, sum.PassRate, 0.25)
	// percentiles over ok only: [100, 200]
	approx(t, sum.TTFTP50Ms, 150)
	approx(t, sum.TTFTP95Ms, 195)
	approx(t, sum.DecodeTPSP50, 15)
	approx(t, sum.DecodeTPSP95, 19.5)
	approx(t, sum.DecodeTPSMean, 15)
	approx(t, sum.TotalWallMs, 3500)
	if sum.TotalCompletionTokens != 110 {
		t.Fatalf("tokens: %d", sum.TotalCompletionTokens)
	}
}

func TestSummarizeEmpty(t *testing.T) {
	sum := Summarize(nil, 0)
	if sum.TotalCases != 0 || sum.PassRate != 0 || sum.TTFTP50Ms != 0 || sum.DecodeTPSMean != 0 {
		t.Fatalf("unexpected: %+v", sum)
	}
}
