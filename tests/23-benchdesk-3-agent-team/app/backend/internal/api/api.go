// Package api implements the BenchDesk HTTP API and static file serving.
package api

import (
	"encoding/json"
	"errors"
	"net/http"
	"strings"

	"benchdesk/internal/runner"
	"benchdesk/internal/store"
)

// Server wires the store and run engine into an http.Handler.
type Server struct {
	st        *store.Store
	eng       *runner.Engine
	staticDir string
}

// New creates an API server. staticDir may be empty (no static serving).
func New(st *store.Store, eng *runner.Engine, staticDir string) *Server {
	return &Server{st: st, eng: eng, staticDir: staticDir}
}

// Handler returns the root HTTP handler.
func (s *Server) Handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /health", s.handleHealth)
	mux.HandleFunc("POST /api/suites", s.handleCreateSuite)
	mux.HandleFunc("GET /api/suites", s.handleListSuites)
	mux.HandleFunc("GET /api/suites/{id}", s.handleGetSuite)
	mux.HandleFunc("DELETE /api/suites/{id}", s.handleDeleteSuite)
	mux.HandleFunc("POST /api/runs", s.handleCreateRun)
	mux.HandleFunc("GET /api/runs", s.handleListRuns)
	mux.HandleFunc("GET /api/runs/{id}", s.handleGetRun)
	mux.HandleFunc("POST /api/runs/{id}/cancel", s.handleCancelRun)
	mux.HandleFunc("DELETE /api/runs/{id}", s.handleDeleteRun)
	mux.HandleFunc("GET /api/runs/{id}/export", s.handleExportRun)
	mux.HandleFunc("GET /api/compare", s.handleCompare)

	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		path := r.URL.Path
		if strings.HasPrefix(path, "/api/") || path == "/health" {
			// Unknown paths under /api/ must return JSON errors, never
			// the default text/plain "404 page not found".
			if _, pattern := mux.Handler(r); pattern == "" {
				writeError(w, http.StatusNotFound, "not found")
				return
			}
			mux.ServeHTTP(w, r)
			return
		}
		if s.staticDir != "" {
			http.FileServer(http.Dir(s.staticDir)).ServeHTTP(w, r)
			return
		}
		writeError(w, http.StatusNotFound, "not found")
	})
}

func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(v)
}

func writeError(w http.ResponseWriter, status int, msg string) {
	writeJSON(w, status, map[string]string{"error": msg})
}

func (s *Server) handleHealth(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, map[string]string{"status": "ok", "version": "1.0.0"})
}

// --- Suites ---

func (s *Server) handleCreateSuite(w http.ResponseWriter, r *http.Request) {
	var suite store.Suite
	dec := json.NewDecoder(r.Body)
	if err := dec.Decode(&suite); err != nil {
		writeError(w, http.StatusBadRequest, "invalid JSON body: "+err.Error())
		return
	}
	if strings.TrimSpace(suite.Name) == "" {
		writeError(w, http.StatusBadRequest, "name must not be empty")
		return
	}
	if len(suite.Cases) == 0 {
		writeError(w, http.StatusBadRequest, "cases must contain at least 1 item")
		return
	}
	seen := make(map[string]bool, len(suite.Cases))
	for i := range suite.Cases {
		c := &suite.Cases[i]
		if strings.TrimSpace(c.ID) == "" {
			writeError(w, http.StatusBadRequest, "case id must not be empty")
			return
		}
		if seen[c.ID] {
			writeError(w, http.StatusBadRequest, "duplicate case id: "+c.ID)
			return
		}
		seen[c.ID] = true
		if strings.TrimSpace(c.Prompt) == "" {
			writeError(w, http.StatusBadRequest, "case prompt must not be empty (case "+c.ID+")")
			return
		}
		if c.Name == "" {
			c.Name = c.ID
		}
		if c.Category == "" {
			c.Category = "general"
		}
		if c.MaxTokens == 0 {
			c.MaxTokens = 256
		}
		if c.MaxTokens < 0 || c.MaxTokens > 32768 {
			writeError(w, http.StatusBadRequest, "case max_tokens must be between 0 and 32768 (case "+c.ID+")")
			return
		}
		if c.ExpectedSubstrings == nil {
			c.ExpectedSubstrings = []string{}
		}
	}
	suite.ID = store.NewID("suite")
	suite.CreatedAt = nowUTC()
	if err := s.st.PutSuite(&suite); err != nil {
		writeError(w, http.StatusInternalServerError, err.Error())
		return
	}
	writeJSON(w, http.StatusCreated, suite)
}

func (s *Server) handleListSuites(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, map[string]any{"suites": s.st.ListSuites()})
}

func (s *Server) handleGetSuite(w http.ResponseWriter, r *http.Request) {
	suite := s.st.GetSuite(r.PathValue("id"))
	if suite == nil {
		writeError(w, http.StatusNotFound, "suite not found")
		return
	}
	writeJSON(w, http.StatusOK, suite)
}

func (s *Server) handleDeleteSuite(w http.ResponseWriter, r *http.Request) {
	if !s.st.DeleteSuite(r.PathValue("id")) {
		writeError(w, http.StatusNotFound, "suite not found")
		return
	}
	w.WriteHeader(http.StatusNoContent)
}

// --- Runs ---

func (s *Server) handleCreateRun(w http.ResponseWriter, r *http.Request) {
	var req runner.CreateRunRequest
	dec := json.NewDecoder(r.Body)
	if err := dec.Decode(&req); err != nil {
		writeError(w, http.StatusBadRequest, "invalid JSON body: "+err.Error())
		return
	}
	run, err := s.eng.CreateRun(req)
	if err != nil {
		switch {
		case errors.Is(err, runner.ErrSuiteNotFound):
			writeError(w, http.StatusNotFound, "suite not found")
		case errors.As(err, new(*runner.ValidationError)):
			writeError(w, http.StatusBadRequest, err.Error())
		default:
			writeError(w, http.StatusInternalServerError, err.Error())
		}
		return
	}
	writeJSON(w, http.StatusAccepted, run)
}

func (s *Server) handleListRuns(w http.ResponseWriter, r *http.Request) {
	runs := s.st.ListRuns(r.URL.Query().Get("suite_id"), r.URL.Query().Get("status"))
	writeJSON(w, http.StatusOK, map[string]any{"runs": runs})
}

func (s *Server) handleGetRun(w http.ResponseWriter, r *http.Request) {
	run := s.st.GetRun(r.PathValue("id"))
	if run == nil {
		writeError(w, http.StatusNotFound, "run not found")
		return
	}
	writeJSON(w, http.StatusOK, run)
}

func (s *Server) handleCancelRun(w http.ResponseWriter, r *http.Request) {
	run, err := s.eng.CancelRun(r.PathValue("id"))
	if err != nil {
		switch {
		case errors.Is(err, runner.ErrRunNotFound):
			writeError(w, http.StatusNotFound, "run not found")
		case errors.Is(err, runner.ErrRunFinished):
			writeError(w, http.StatusConflict, "run already finished")
		default:
			writeError(w, http.StatusInternalServerError, err.Error())
		}
		return
	}
	writeJSON(w, http.StatusOK, run)
}

func (s *Server) handleDeleteRun(w http.ResponseWriter, r *http.Request) {
	err := s.eng.DeleteRun(r.PathValue("id"))
	if err != nil {
		switch {
		case errors.Is(err, runner.ErrRunNotFound):
			writeError(w, http.StatusNotFound, "run not found")
		case errors.Is(err, runner.ErrRunActive):
			writeError(w, http.StatusConflict, "cannot delete active run")
		default:
			writeError(w, http.StatusInternalServerError, err.Error())
		}
		return
	}
	w.WriteHeader(http.StatusNoContent)
}
