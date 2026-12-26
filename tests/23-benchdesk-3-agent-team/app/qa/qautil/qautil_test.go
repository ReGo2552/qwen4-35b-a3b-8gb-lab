package qautil

import (
	"math"
	"strings"
	"testing"

	"benchdesk-qa/mockllm"
)

func TestPercentileContractFormula(t *testing.T) {
	cases := []struct {
		name string
		vals []float64
		q    float64
		want float64
	}{
		{"empty", nil, 0.5, 0},
		{"single p50", []float64{42}, 0.5, 42},
		{"single p95", []float64{7}, 0.95, 7},
		{"two p50 interpolation", []float64{10, 20}, 0.5, 15},
		{"two p95 interpolation", []float64{10, 20}, 0.95, 19.5},
		{"five p50", []float64{5, 1, 3, 2, 4}, 0.5, 3},
		{"five p95", []float64{100, 200, 300, 400, 500}, 0.95, 480},
		{"unsorted input", []float64{300, 100, 200}, 0.5, 200},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			got := Percentile(tc.vals, tc.q)
			if math.Abs(got-tc.want) > 1e-9 {
				t.Fatalf("Percentile(%v, %v) = %v, want %v", tc.vals, tc.q, got, tc.want)
			}
		})
	}
	// Input must not be mutated.
	orig := []float64{3, 1, 2}
	Percentile(orig, 0.5)
	if orig[0] != 3 {
		t.Fatalf("Percentile mutated input: %v", orig)
	}
}

func TestDecodeTPSFormula(t *testing.T) {
	// gen_ms > 1 -> tokens / (gen_ms/1000)
	got := DecodeTPS(10, 100, 1000) // gen = 900ms -> 10/0.9
	if math.Abs(got-10/0.9) > 1e-9 {
		t.Fatalf("DecodeTPS = %v", got)
	}
	// completion_tokens == 0 -> 0
	if DecodeTPS(0, 100, 1000) != 0 {
		t.Fatal("zero tokens must yield 0")
	}
	// gen_ms <= 1 but total_ms > 0 -> tokens / (total_ms/1000)
	got = DecodeTPS(4, 100, 100) // nostream: gen = 0
	if math.Abs(got-40) > 1e-9 {
		t.Fatalf("DecodeTPS fallback = %v, want 40", got)
	}
	// everything zero -> 0
	if DecodeTPS(4, 0, 0) != 0 {
		t.Fatal("zero total must yield 0")
	}
}

func TestErrorJSON(t *testing.T) {
	msg, ok := ErrorJSON([]byte(`{"error":"boom"}`))
	if !ok || msg != "boom" {
		t.Fatalf("ErrorJSON = %q, %v", msg, ok)
	}
	if _, ok := ErrorJSON([]byte(`{"status":"ok"}`)); ok {
		t.Fatal("expected no error field")
	}
	if _, ok := ErrorJSON([]byte(`not json`)); ok {
		t.Fatal("expected parse failure")
	}
}

func TestPromptWith(t *testing.T) {
	p := PromptWith("do something", mockllm.DefaultDirective())
	if !strings.Contains(p, "{mock") || !strings.Contains(p, "scenario=normal") {
		t.Fatalf("bad prompt: %q", p)
	}
	if got := mockllm.ParseDirective(p); got != mockllm.DefaultDirective() {
		t.Fatalf("round-trip mismatch: %+v", got)
	}
}

