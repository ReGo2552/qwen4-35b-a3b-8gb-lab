// Package store provides thread-safe, atomic JSON persistence for
// BenchDesk suites and runs, plus the shared data model.
package store

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"sort"
	"sync"
	"time"
)

// Case is a single benchmark case inside a suite.
type Case struct {
	ID                 string   `json:"id"`
	Name               string   `json:"name"`
	Category           string   `json:"category"`
	Prompt             string   `json:"prompt"`
	SystemPrompt       string   `json:"system_prompt"`
	MaxTokens          int      `json:"max_tokens"`
	ExpectedSubstrings []string `json:"expected_substrings"`
}

// Suite is a named collection of benchmark cases.
type Suite struct {
	ID          string    `json:"id"`
	Name        string    `json:"name"`
	Description string    `json:"description"`
	CreatedAt   time.Time `json:"created_at"`
	Cases       []Case    `json:"cases"`
}

// CaseResult is the outcome of running a single case.
type CaseResult struct {
	CaseID            string   `json:"case_id"`
	CaseName          string   `json:"case_name"`
	Category          string   `json:"category"`
	Status            string   `json:"status"` // ok | error | canceled
	Passed            bool     `json:"passed"`
	TTFTMs            float64  `json:"ttft_ms"`
	TotalMs           float64  `json:"total_ms"`
	PromptTokens      int      `json:"prompt_tokens"`
	CompletionTokens  int      `json:"completion_tokens"`
	DecodeTPS         float64  `json:"decode_tps"`
	OutputText        string   `json:"output_text"`
	MissingSubstrings []string `json:"missing_substrings"`
	Error             string   `json:"error"`
}

// RunSummary aggregates results of a run.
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

// Run is a benchmark execution of a suite snapshot.
type Run struct {
	ID          string       `json:"id"`
	SuiteID     string       `json:"suite_id"`
	SuiteName   string       `json:"suite_name"`
	Label       string       `json:"label"`
	BaseURL     string       `json:"base_url"`
	Model       string       `json:"model"`
	APIKey      string       `json:"-"` // never echoed, never persisted
	Temperature float64      `json:"temperature"`
	MinP        float64      `json:"min_p"`
	Concurrency int          `json:"concurrency"`
	TimeoutSec  int          `json:"timeout_sec"`
	Status      string       `json:"status"` // queued | running | completed | canceled
	CreatedAt   time.Time    `json:"created_at"`
	FinishedAt  *time.Time   `json:"finished_at"`
	Summary     RunSummary   `json:"summary"`
	Results     []CaseResult `json:"results"`
}

// NewID returns a URL-safe unique identifier like "suite-abc123def".
func NewID(prefix string) string {
	b := make([]byte, 6)
	_, _ = rand.Read(b)
	return prefix + "-" + hex.EncodeToString(b)
}

// Store holds suites and runs in memory with JSON persistence on disk.
type Store struct {
	mu     sync.RWMutex
	dir    string
	suites map[string]*Suite
	runs   map[string]*Run
}

// New creates the data directory layout and loads any existing data.
func New(dir string) (*Store, error) {
	for _, sub := range []string{dir, filepath.Join(dir, "suites"), filepath.Join(dir, "runs")} {
		if err := os.MkdirAll(sub, 0o755); err != nil {
			return nil, err
		}
	}
	s := &Store{
		dir:    dir,
		suites: make(map[string]*Suite),
		runs:   make(map[string]*Run),
	}
	s.load()
	return s, nil
}

func (s *Store) load() {
	_ = filepath.Walk(filepath.Join(s.dir, "suites"), func(path string, info os.FileInfo, err error) error {
		if err != nil || info == nil || info.IsDir() {
			return nil
		}
		if filepath.Ext(path) != ".json" {
			return nil
		}
		var suite Suite
		data, err := os.ReadFile(path)
		if err != nil {
			return nil
		}
		if json.Unmarshal(data, &suite) == nil && suite.ID != "" {
			s.suites[suite.ID] = &suite
		}
		return nil
	})
	_ = filepath.Walk(filepath.Join(s.dir, "runs"), func(path string, info os.FileInfo, err error) error {
		if err != nil || info == nil || info.IsDir() {
			return nil
		}
		if filepath.Ext(path) != ".json" {
			return nil
		}
		var run Run
		data, err := os.ReadFile(path)
		if err != nil {
			return nil
		}
		if json.Unmarshal(data, &run) == nil && run.ID != "" {
			s.runs[run.ID] = &run
		}
		return nil
	})
}

// writeAtomic marshals v and writes it to path via temp file + rename.
func writeAtomic(path string, v any) error {
	data, err := json.MarshalIndent(v, "", "  ")
	if err != nil {
		return err
	}
	data = append(data, '\n')
	dir := filepath.Dir(path)
	tmp, err := os.CreateTemp(dir, ".tmp-*")
	if err != nil {
		return err
	}
	tmpName := tmp.Name()
	if _, err := tmp.Write(data); err != nil {
		tmp.Close()
		os.Remove(tmpName)
		return err
	}
	if err := tmp.Close(); err != nil {
		os.Remove(tmpName)
		return err
	}
	if err := os.Rename(tmpName, path); err != nil {
		os.Remove(tmpName)
		return err
	}
	return nil
}

// --- Suites ---

// PutSuite stores a suite in memory and persists it to disk.
func (s *Store) PutSuite(suite *Suite) error {
	s.mu.Lock()
	s.suites[suite.ID] = suite
	s.mu.Unlock()
	return writeAtomic(filepath.Join(s.dir, "suites", suite.ID+".json"), suite)
}

// GetSuite returns the suite with the given id, or nil.
func (s *Store) GetSuite(id string) *Suite {
	s.mu.RLock()
	defer s.mu.RUnlock()
	return s.suites[id]
}

// ListSuites returns all suites sorted by created_at descending.
func (s *Store) ListSuites() []*Suite {
	s.mu.RLock()
	out := make([]*Suite, 0, len(s.suites))
	for _, su := range s.suites {
		out = append(out, su)
	}
	s.mu.RUnlock()
	sort.SliceStable(out, func(i, j int) bool {
		return out[i].CreatedAt.After(out[j].CreatedAt)
	})
	return out
}

// DeleteSuite removes a suite from memory and disk. Returns false if absent.
func (s *Store) DeleteSuite(id string) bool {
	s.mu.Lock()
	if _, ok := s.suites[id]; !ok {
		s.mu.Unlock()
		return false
	}
	delete(s.suites, id)
	s.mu.Unlock()
	_ = os.Remove(filepath.Join(s.dir, "suites", id+".json"))
	return true
}

// --- Runs ---

// PutRun stores a run in memory; if persist is true it is also written to disk.
func (s *Store) PutRun(run *Run, persist bool) error {
	s.mu.Lock()
	s.runs[run.ID] = run
	s.mu.Unlock()
	if persist {
		return writeAtomic(filepath.Join(s.dir, "runs", run.ID+".json"), run)
	}
	return nil
}

// GetRun returns the run with the given id, or nil.
func (s *Store) GetRun(id string) *Run {
	s.mu.RLock()
	defer s.mu.RUnlock()
	return s.runs[id]
}

// ListRuns returns runs (optionally filtered by suite_id and status)
// sorted by created_at descending.
func (s *Store) ListRuns(suiteID, status string) []*Run {
	s.mu.RLock()
	out := make([]*Run, 0, len(s.runs))
	for _, r := range s.runs {
		if suiteID != "" && r.SuiteID != suiteID {
			continue
		}
		if status != "" && r.Status != status {
			continue
		}
		out = append(out, r)
	}
	s.mu.RUnlock()
	sort.SliceStable(out, func(i, j int) bool {
		return out[i].CreatedAt.After(out[j].CreatedAt)
	})
	return out
}

// DeleteRun removes a run from memory and disk. Returns false if absent.
func (s *Store) DeleteRun(id string) bool {
	s.mu.Lock()
	if _, ok := s.runs[id]; !ok {
		s.mu.Unlock()
		return false
	}
	delete(s.runs, id)
	s.mu.Unlock()
	_ = os.Remove(filepath.Join(s.dir, "runs", id+".json"))
	return true
}
