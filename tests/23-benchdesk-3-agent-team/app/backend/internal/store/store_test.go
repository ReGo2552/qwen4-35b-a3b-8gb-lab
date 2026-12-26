package store

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestStoreSuitePersistence(t *testing.T) {
	dir := t.TempDir()
	st, err := New(dir)
	if err != nil {
		t.Fatal(err)
	}
	suite := &Suite{
		ID:        "suite-persist",
		Name:      "Persist",
		CreatedAt: time.Now().UTC(),
		Cases:     []Case{{ID: "c1", Name: "c1", Category: "general", Prompt: "p", MaxTokens: 256, ExpectedSubstrings: []string{}}},
	}
	if err := st.PutSuite(suite); err != nil {
		t.Fatal(err)
	}

	// Simulate restart: new store over the same dir.
	st2, err := New(dir)
	if err != nil {
		t.Fatal(err)
	}
	got := st2.GetSuite("suite-persist")
	if got == nil {
		t.Fatal("suite not reloaded")
	}
	if got.Name != "Persist" || len(got.Cases) != 1 || got.Cases[0].ID != "c1" {
		t.Fatalf("unexpected suite: %+v", got)
	}

	// File exists under suites/.
	if _, err := os.Stat(filepath.Join(dir, "suites", "suite-persist.json")); err != nil {
		t.Fatalf("suite file missing: %v", err)
	}
}

func TestStoreRunPersistenceAndAPIKeyExclusion(t *testing.T) {
	dir := t.TempDir()
	st, err := New(dir)
	if err != nil {
		t.Fatal(err)
	}
	run := &Run{
		ID:      "run-persist",
		SuiteID: "suite-persist",
		Status:  "completed",
		APIKey:  "sk-super-secret-key",
		Results: []CaseResult{},
	}
	if err := st.PutRun(run, true); err != nil {
		t.Fatal(err)
	}

	// API key must never appear on disk.
	data, err := os.ReadFile(filepath.Join(dir, "runs", "run-persist.json"))
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(data), "sk-super-secret-key") || strings.Contains(string(data), "api_key") {
		t.Fatalf("api key leaked to disk: %s", data)
	}

	st2, err := New(dir)
	if err != nil {
		t.Fatal(err)
	}
	got := st2.GetRun("run-persist")
	if got == nil {
		t.Fatal("run not reloaded")
	}
	if got.APIKey != "" {
		t.Fatal("api key should be empty after reload")
	}
}

func TestStoreRunFilteringAndSorting(t *testing.T) {
	dir := t.TempDir()
	st, err := New(dir)
	if err != nil {
		t.Fatal(err)
	}
	base := time.Now().UTC()
	mk := func(id, suiteID, status string, offset time.Duration) *Run {
		return &Run{ID: id, SuiteID: suiteID, Status: status, CreatedAt: base.Add(offset), Results: []CaseResult{}}
	}
	_ = st.PutRun(mk("run-old", "s1", "completed", -2*time.Minute), false)
	_ = st.PutRun(mk("run-mid", "s1", "canceled", -1*time.Minute), false)
	_ = st.PutRun(mk("run-new", "s2", "completed", 0), false)

	all := st.ListRuns("", "")
	if len(all) != 3 || all[0].ID != "run-new" || all[1].ID != "run-mid" || all[2].ID != "run-old" {
		t.Fatalf("bad sort order: %v", []string{all[0].ID, all[1].ID, all[2].ID})
	}
	bySuite := st.ListRuns("s1", "")
	if len(bySuite) != 2 {
		t.Fatalf("suite filter failed: %d", len(bySuite))
	}
	byStatus := st.ListRuns("", "completed")
	if len(byStatus) != 2 {
		t.Fatalf("status filter failed: %d", len(byStatus))
	}
	both := st.ListRuns("s1", "canceled")
	if len(both) != 1 || both[0].ID != "run-mid" {
		t.Fatalf("combined filter failed: %+v", both)
	}
}

func TestStoreDelete(t *testing.T) {
	dir := t.TempDir()
	st, err := New(dir)
	if err != nil {
		t.Fatal(err)
	}
	_ = st.PutSuite(&Suite{ID: "s-del", CreatedAt: time.Now().UTC()})
	_ = st.PutRun(&Run{ID: "r-del", Status: "completed", Results: []CaseResult{}}, true)

	if !st.DeleteSuite("s-del") {
		t.Fatal("delete suite failed")
	}
	if st.DeleteSuite("s-del") {
		t.Fatal("double delete should fail")
	}
	if !st.DeleteRun("r-del") {
		t.Fatal("delete run failed")
	}
	if st.DeleteRun("r-del") {
		t.Fatal("double delete run should fail")
	}
	if _, err := os.Stat(filepath.Join(dir, "suites", "s-del.json")); !os.IsNotExist(err) {
		t.Fatal("suite file should be removed")
	}
	if _, err := os.Stat(filepath.Join(dir, "runs", "r-del.json")); !os.IsNotExist(err) {
		t.Fatal("run file should be removed")
	}
}

func TestNewIDUnique(t *testing.T) {
	seen := make(map[string]bool)
	for i := 0; i < 1000; i++ {
		id := NewID("suite")
		if seen[id] {
			t.Fatalf("duplicate id: %s", id)
		}
		seen[id] = true
		if !strings.HasPrefix(id, "suite-") {
			t.Fatalf("bad prefix: %s", id)
		}
	}
}
