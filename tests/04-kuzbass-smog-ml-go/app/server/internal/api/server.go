package api

import (
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"time"

	"kuzbass-smog/internal/inference"
)

const maxBodyBytes = 1 << 20

type Server struct {
	bundle    *inference.Bundle
	bundleRaw json.RawMessage
	eda       map[string]any
	backtest  map[string]json.RawMessage
	btStart   time.Time
}

func New(artifactsDir string) (*Server, error) {
	bundle, err := inference.LoadBundle(artifactsDir + "/model_bundle.json")
	if err != nil {
		return nil, err
	}
	edaBytes, err := os.ReadFile(filepath.Clean(artifactsDir + "/eda_summary.json"))
	if err != nil {
		return nil, err
	}
	var edaRaw map[string]any
	if err := json.Unmarshal(edaBytes, &edaRaw); err != nil {
		return nil, fmt.Errorf("eda_summary.json: %w", err)
	}
	btBytes, err := os.ReadFile(filepath.Clean(artifactsDir + "/backtest_2026.json"))
	if err != nil {
		return nil, err
	}
	var bt struct {
		Start string                    `json:"start"`
		Cities map[string]json.RawMessage `json:"cities"`
	}
	if err := json.Unmarshal(btBytes, &bt); err != nil {
		return nil, fmt.Errorf("backtest_2026.json: %w", err)
	}
	start, err := time.Parse("2006-01-02T15:04", bt.Start)
	if err != nil {
		return nil, fmt.Errorf("разбор start бэктеста: %w", err)
	}
	bundleRaw, err := os.ReadFile(filepath.Clean(artifactsDir + "/model_bundle.json"))
	if err != nil {
		return nil, err
	}
	return &Server{bundle: bundle, bundleRaw: bundleRaw, eda: edaRaw,
		backtest: bt.Cities, btStart: start}, nil
}

func (s *Server) Handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /api/health", s.handleHealth)
	mux.HandleFunc("GET /api/overview", s.handleOverview)
	mux.HandleFunc("GET /api/eda", s.handleEda)
	mux.HandleFunc("GET /api/backtest", s.handleBacktest)
	mux.HandleFunc("POST /api/predict", s.handlePredict)
	return mux
}

func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	enc := json.NewEncoder(w)
	enc.SetEscapeHTML(false)
	_ = enc.Encode(v)
}

func writeErr(w http.ResponseWriter, status int, msg string) {
	writeJSON(w, status, map[string]string{"error": msg})
}

func decodeBody(r *http.Request, dst any) error {
	body, err := io.ReadAll(io.LimitReader(r.Body, maxBodyBytes))
	if err != nil {
		return err
	}
	dec := json.NewDecoder(bytesReader(body))
	dec.DisallowUnknownFields()
	if err := dec.Decode(dst); err != nil {
		return err
	}
	return nil
}