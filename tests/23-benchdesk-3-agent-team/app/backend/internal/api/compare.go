package api

import (
	"fmt"
	"net/http"
	"strings"
	"time"

	"benchdesk/internal/store"
)

func nowUTC() time.Time { return time.Now().UTC() }

// --- Compare ---

type compareRun struct {
	ID          string           `json:"id"`
	Label       string           `json:"label"`
	Model       string           `json:"model"`
	Temperature float64          `json:"temperature"`
	MinP        float64          `json:"min_p"`
	Status      string           `json:"status"`
	Summary     store.RunSummary `json:"summary"`
}

type compareDeltas struct {
	PassRateDelta     float64 `json:"pass_rate_delta"`
	TTFTP50DeltaMs    float64 `json:"ttft_p50_delta_ms"`
	TTFTP50Pct        float64 `json:"ttft_p50_pct"`
	DecodeTPSP50Delta float64 `json:"decode_tps_p50_delta"`
	DecodeTPSP50Pct   float64 `json:"decode_tps_p50_pct"`
}

type compareCase struct {
	CaseID      string  `json:"case_id"`
	CaseName    string  `json:"case_name"`
	Category    string  `json:"category"`
	BaseStatus  string  `json:"base_status"`
	CandStatus  string  `json:"cand_status"`
	BasePassed  bool    `json:"base_passed"`
	CandPassed  bool    `json:"cand_passed"`
	Regression  bool    `json:"regression"`
	Improvement bool    `json:"improvement"`
	BaseTTFTMs  float64 `json:"base_ttft_ms"`
	CandTTFTMs  float64 `json:"cand_ttft_ms"`
	BaseTPS     float64 `json:"base_tps"`
	CandTPS     float64 `json:"cand_tps"`
}

type compareResponse struct {
	BaseRun compareRun    `json:"base_run"`
	CandRun compareRun    `json:"cand_run"`
	Deltas  compareDeltas `json:"deltas"`
	Cases   []compareCase `json:"cases"`
}

func toCompareRun(r *store.Run) compareRun {
	return compareRun{
		ID:          r.ID,
		Label:       r.Label,
		Model:       r.Model,
		Temperature: r.Temperature,
		MinP:        r.MinP,
		Status:      r.Status,
		Summary:     r.Summary,
	}
}

func pctDelta(cand, base float64) float64 {
	if base == 0 {
		return 0
	}
	return ((cand - base) / base) * 100.0
}

func (s *Server) handleCompare(w http.ResponseWriter, r *http.Request) {
	q := r.URL.Query()
	baseID := q.Get("base")
	candID := q.Get("cand")
	if baseID == "" || candID == "" {
		writeError(w, http.StatusBadRequest, "base and cand query parameters are required")
		return
	}
	base := s.st.GetRun(baseID)
	if base == nil {
		writeError(w, http.StatusNotFound, "run not found: "+baseID)
		return
	}
	cand := s.st.GetRun(candID)
	if cand == nil {
		writeError(w, http.StatusNotFound, "run not found: "+candID)
		return
	}

	resp := compareResponse{
		BaseRun: toCompareRun(base),
		CandRun: toCompareRun(cand),
	}
	resp.Deltas.PassRateDelta = cand.Summary.PassRate - base.Summary.PassRate
	resp.Deltas.TTFTP50DeltaMs = cand.Summary.TTFTP50Ms - base.Summary.TTFTP50Ms
	resp.Deltas.TTFTP50Pct = pctDelta(cand.Summary.TTFTP50Ms, base.Summary.TTFTP50Ms)
	resp.Deltas.DecodeTPSP50Delta = cand.Summary.DecodeTPSP50 - base.Summary.DecodeTPSP50
	resp.Deltas.DecodeTPSP50Pct = pctDelta(cand.Summary.DecodeTPSP50, base.Summary.DecodeTPSP50)

	byID := func(r *store.Run) map[string]store.CaseResult {
		m := make(map[string]store.CaseResult, len(r.Results))
		for _, res := range r.Results {
			m[res.CaseID] = res
		}
		return m
	}
	baseRes, candRes := byID(base), byID(cand)

	resp.Cases = []compareCase{}
	seen := make(map[string]bool)
	add := func(id string) {
		if seen[id] {
			return
		}
		seen[id] = true
		cc := compareCase{CaseID: id}
		if b, ok := baseRes[id]; ok {
			cc.CaseName = b.CaseName
			cc.Category = b.Category
			cc.BaseStatus = b.Status
			cc.BasePassed = b.Passed
			cc.BaseTTFTMs = b.TTFTMs
			cc.BaseTPS = b.DecodeTPS
		}
		if c, ok := candRes[id]; ok {
			if cc.CaseName == "" {
				cc.CaseName = c.CaseName
			}
			if cc.Category == "" {
				cc.Category = c.Category
			}
			cc.CandStatus = c.Status
			cc.CandPassed = c.Passed
			cc.CandTTFTMs = c.TTFTMs
			cc.CandTPS = c.DecodeTPS
		}
		cc.Regression = cc.BasePassed && !cc.CandPassed
		cc.Improvement = !cc.BasePassed && cc.CandPassed
		resp.Cases = append(resp.Cases, cc)
	}
	for _, res := range base.Results {
		add(res.CaseID)
	}
	for _, res := range cand.Results {
		add(res.CaseID)
	}

	writeJSON(w, http.StatusOK, resp)
}

// --- Export ---

func (s *Server) handleExportRun(w http.ResponseWriter, r *http.Request) {
	run := s.st.GetRun(r.PathValue("id"))
	if run == nil {
		writeError(w, http.StatusNotFound, "run not found")
		return
	}
	format := r.URL.Query().Get("format")
	if format == "" {
		format = "markdown"
	}
	switch format {
	case "json":
		writeJSON(w, http.StatusOK, run)
	case "markdown":
		w.Header().Set("Content-Type", "text/markdown; charset=utf-8")
		w.WriteHeader(http.StatusOK)
		fmt.Fprint(w, renderMarkdown(run))
	default:
		writeError(w, http.StatusBadRequest, "invalid format: "+format)
	}
}

func renderMarkdown(run *store.Run) string {
	var b strings.Builder
	fmt.Fprintf(&b, "# BenchDesk Run: %s\n\n", run.Label)
	fmt.Fprintf(&b, "- **Run ID:** %s\n", run.ID)
	fmt.Fprintf(&b, "- **Suite:** %s\n", run.SuiteName)
	fmt.Fprintf(&b, "- **Model:** %s\n", run.Model)
	fmt.Fprintf(&b, "- **Temperature:** %g\n", run.Temperature)
	fmt.Fprintf(&b, "- **Min_p:** %g\n", run.MinP)
	fmt.Fprintf(&b, "- **Status:** %s\n", run.Status)
	fmt.Fprintf(&b, "- **Created at:** %s\n", run.CreatedAt.Format(time.RFC3339))
	if run.FinishedAt != nil {
		fmt.Fprintf(&b, "- **Finished at:** %s\n", run.FinishedAt.Format(time.RFC3339))
	}
	sum := run.Summary
	fmt.Fprintf(&b, "\n## Summary\n\n")
	fmt.Fprintf(&b, "- **pass_rate:** %.4f (%d/%d passed)\n", sum.PassRate, sum.PassedCases, sum.TotalCases)
	fmt.Fprintf(&b, "- **ttft_p50_ms:** %.2f\n", sum.TTFTP50Ms)
	fmt.Fprintf(&b, "- **ttft_p95_ms:** %.2f\n", sum.TTFTP95Ms)
	fmt.Fprintf(&b, "- **decode_tps_p50:** %.2f\n", sum.DecodeTPSP50)
	fmt.Fprintf(&b, "- **decode_tps_p95:** %.2f\n", sum.DecodeTPSP95)
	fmt.Fprintf(&b, "\n## Cases\n\n")
	b.WriteString("| case_id | status | passed | ttft_ms | decode_tps |\n")
	b.WriteString("|---------|--------|--------|---------|------------|\n")
	for _, res := range run.Results {
		fmt.Fprintf(&b, "| %s | %s | %t | %.2f | %.2f |\n",
			res.CaseID, res.Status, res.Passed, res.TTFTMs, res.DecodeTPS)
	}
	return b.String()
}
