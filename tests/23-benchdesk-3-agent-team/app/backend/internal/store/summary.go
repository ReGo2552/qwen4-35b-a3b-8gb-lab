package store

import (
	"math"
	"sort"
	"time"
)

// Percentile computes the q-quantile (0..1) of values using the exact
// linear-interpolation formula from CONTRACT.md. Values are NOT mutated;
// an internal sorted copy is used.
func Percentile(values []float64, q float64) float64 {
	n := len(values)
	if n == 0 {
		return 0
	}
	if n == 1 {
		return values[0]
	}
	sorted := make([]float64, n)
	copy(sorted, values)
	sort.Float64s(sorted)
	pos := q * float64(n-1)
	lo := int(math.Floor(pos))
	hi := int(math.Ceil(pos))
	return sorted[lo] + (pos-float64(lo))*(sorted[hi]-sorted[lo])
}

// Summarize computes the RunSummary for a set of case results.
// Percentiles and mean are computed ONLY over results with status == "ok".
func Summarize(results []CaseResult, wall time.Duration) RunSummary {
	var sum RunSummary
	sum.TotalCases = len(results)
	var ttfts, tps []float64
	for _, r := range results {
		switch r.Status {
		case "canceled":
			// not completed
		default:
			sum.CompletedCases++
		}
		if r.Status == "ok" {
			ttfts = append(ttfts, r.TTFTMs)
			tps = append(tps, r.DecodeTPS)
		}
		if r.Status == "error" {
			sum.ErrorCases++
		}
		if r.Passed {
			sum.PassedCases++
		}
		sum.TotalCompletionTokens += r.CompletionTokens
	}
	if sum.TotalCases > 0 {
		sum.PassRate = float64(sum.PassedCases) / float64(sum.TotalCases)
	}
	sum.TTFTP50Ms = Percentile(ttfts, 0.50)
	sum.TTFTP95Ms = Percentile(ttfts, 0.95)
	sum.DecodeTPSP50 = Percentile(tps, 0.50)
	sum.DecodeTPSP95 = Percentile(tps, 0.95)
	if len(tps) > 0 {
		var total float64
		for _, v := range tps {
			total += v
		}
		sum.DecodeTPSMean = total / float64(len(tps))
	}
	sum.TotalWallMs = float64(wall.Microseconds()) / 1000.0
	return sum
}
