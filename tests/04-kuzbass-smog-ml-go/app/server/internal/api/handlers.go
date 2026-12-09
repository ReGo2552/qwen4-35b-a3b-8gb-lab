package api

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"sort"
	"strconv"
	"strings"
	"time"

	"kuzbass-smog/internal/inference"
)

func bytesReader(b []byte) io.Reader { return bytes.NewReader(b) }

func (s *Server) handleHealth(w http.ResponseWriter, _ *http.Request) {
	cities := make([]string, 0, len(s.bundle.CityIndex))
	for c := range s.bundle.CityIndex {
		cities = append(cities, c)
	}
	sort.Strings(cities)
	writeJSON(w, http.StatusOK, map[string]any{
		"status":       "ok",
		"models":       len(s.bundle.Models),
		"trees_total":  s.bundle.TreeCount(),
		"cities":       cities,
		"feature_count": len(s.bundle.FeatureNames),
	})
}

func (s *Server) handleOverview(w http.ResponseWriter, _ *http.Request) {
	var bundle map[string]any
	if err := json.Unmarshal(s.bundleRaw, &bundle); err != nil {
		writeErr(w, http.StatusInternalServerError, "битый model_bundle.json")
		return
	}
	// Деревья моделей браузеру не нужны (инференс идёт в Go) — отдаём
	// только компактную сводку вместо мегабайтного dump_model.
	if models, ok := bundle["models"].(map[string]any); ok {
		slim := make(map[string]any, len(models))
		for name, m := range models {
			mm, _ := m.(map[string]any)
			if mm == nil {
				continue
			}
			slim[name] = map[string]any{"kind": mm["kind"], "num_trees": mm["num_trees"]}
		}
		bundle["models"] = slim
	}
	summaries := map[string]any{}
	if cities, ok := s.eda["cities"].(map[string]any); ok {
		for cid, c := range cities {
			cm, ok := c.(map[string]any)
			if !ok {
				continue
			}
			summaries[cid] = map[string]any{"name_ru": cm["name_ru"], "summary": cm["summary"]}
		}
	}
	bundle["city_summaries"] = summaries
	writeJSON(w, http.StatusOK, bundle)
}

func (s *Server) handleEda(w http.ResponseWriter, r *http.Request) {
	city := r.URL.Query().Get("city")
	cities, ok := s.eda["cities"].(map[string]any)
	if !ok {
		writeErr(w, http.StatusInternalServerError, "битый eda_summary.json")
		return
	}
	cityData, ok := cities[city].(map[string]any)
	if !ok {
		writeErr(w, http.StatusBadRequest, "неизвестный город: "+city)
		return
	}
	writeJSON(w, http.StatusOK, cityData)
}

type btSeries struct {
	N           int       `json:"n"`
	HourOffsets []int     `json:"hour_offsets"`
	Actual6h    []float64 `json:"actual_6h"`
	Actual24h   []float64 `json:"actual_24h"`
	Pred6h      []float64 `json:"pred_6h"`
	Pred24h     []float64 `json:"pred_24h"`
	Naive       []float64 `json:"naive"`
	Prob6h      []float64 `json:"prob_nmu_6h"`
	Temp        []float64 `json:"temp"`
	WindSpeed   []float64 `json:"wind_speed"`
}

type btPoint struct {
	Time      string  `json:"time"`
	Actual6h  float64 `json:"actual_6h"`
	Actual24h float64 `json:"actual_24h"`
	Pred6h    float64 `json:"pred_6h"`
	Pred24h   float64 `json:"pred_24h"`
	Naive     float64 `json:"naive"`
	ProbNMU6h float64 `json:"prob_nmu_6h"`
	Temp      float64 `json:"temp"`
	WindSpeed float64 `json:"wind_speed"`
}

func (s *Server) handleBacktest(w http.ResponseWriter, r *http.Request) {
	q := r.URL.Query()
	city := q.Get("city")
	raw, ok := s.backtest[city]
	if !ok {
		writeErr(w, http.StatusBadRequest, "неизвестный город: "+city)
		return
	}
	var series btSeries
	if err := json.Unmarshal(raw, &series); err != nil {
		writeErr(w, http.StatusInternalServerError, "битый ряд бэктеста")
		return
	}
	step := 1
	if v := q.Get("step"); v != "" {
		n, err := strconv.Atoi(v)
		if err != nil || n < 1 || n > 1000 {
			writeErr(w, http.StatusBadRequest, "step должен быть целым 1..1000")
			return
		}
		step = n
	}
	from, err := parseDate(q.Get("from"), false)
	if err != nil {
		writeErr(w, http.StatusBadRequest, "from: ожидается дата YYYY-MM-DD")
		return
	}
	to, err := parseDate(q.Get("to"), true)
	if err != nil {
		writeErr(w, http.StatusBadRequest, "to: ожидается дата YYYY-MM-DD")
		return
	}
	if to.Before(from) {
		writeErr(w, http.StatusBadRequest, "to раньше from")
		return
	}
	points := make([]btPoint, 0, series.N/step+1)
	for i := 0; i < series.N; i += step {
		t := s.btStart.Add(time.Duration(series.HourOffsets[i]) * time.Hour)
		if t.Before(from) || t.After(to) {
			continue
		}
		points = append(points, btPoint{
			Time: t.Format("2006-01-02T15:04"),
			Actual6h: series.Actual6h[i], Actual24h: series.Actual24h[i],
			Pred6h: series.Pred6h[i], Pred24h: series.Pred24h[i],
			Naive: series.Naive[i], ProbNMU6h: series.Prob6h[i],
			Temp: series.Temp[i], WindSpeed: series.WindSpeed[i],
		})
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"city": city, "from": from.Format("2006-01-02"), "to": to.Format("2006-01-02"),
		"step": step, "points": points,
	})
}

func parseDate(v string, endOfDay bool) (time.Time, error) {
	if v == "" {
		if endOfDay {
			return time.Date(2026, 12, 31, 23, 59, 59, 0, time.UTC), nil
		}
		return time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC), nil
	}
	t, err := time.Parse("2006-01-02", v)
	if err != nil {
		return time.Time{}, errors.New("неверный формат даты")
	}
	if endOfDay {
		t = t.Add(23*time.Hour + 59*time.Minute)
	}
	return t, nil
}

type rangeCheck struct {
	field  string
	lo, hi float64
}

var predictRanges = []rangeCheck{
	{"pm25_now", 0, 1000}, {"pm25_delta_6h", -500, 500}, {"pm10_now", 0, 2000},
	{"temperature_c", -60, 50}, {"wind_speed_ms", 0, 40}, {"wind_dir_deg", 0, 360},
	{"pressure_hpa", 880, 1100}, {"humidity_pct", 0, 100},
}

func (s *Server) handlePredict(w http.ResponseWriter, r *http.Request) {
	var in inference.SimInput
	if err := decodeBody(r, &in); err != nil {
		writeErr(w, http.StatusBadRequest, "битый JSON: "+err.Error())
		return
	}
	if err := s.validate(in); err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	x, err := s.bundle.BuildFeatures(in)
	if err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	pred, err := s.bundle.Predict(x)
	if err != nil {
		writeErr(w, http.StatusInternalServerError, err.Error())
		return
	}
	factors, err := s.bundle.FactorContributions(in)
	if err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"city": in.City,
		"prediction": pred,
		"risk_status": inference.RiskStatus(pred.PredPM25_6h, pred.ProbNMU_6h),
		"nmu_threshold_prob": s.bundle.Thresholds["nmu6"],
		"factors": factors,
	})
}

func (s *Server) validate(in inference.SimInput) error {
	if strings.TrimSpace(in.City) == "" {
		return errors.New("city обязателен")
	}
	if _, ok := s.bundle.CityIndex[in.City]; !ok {
		return errors.New("неизвестный город: " + in.City)
	}
	for _, rc := range predictRanges {
		v := fieldByJSON(in, rc.field)
		if v != v {
			return errors.New("поле " + rc.field + ": NaN недопустимо")
		}
		if v < rc.lo || v > rc.hi {
		return errors.New("поле " + rc.field + ": значение вне диапазона [" +
			strconv.FormatFloat(rc.lo, 'g', -1, 64) + ", " +
			strconv.FormatFloat(rc.hi, 'g', -1, 64) + "]")
		}
	}
	if in.Month < 1 || in.Month > 12 {
		return errors.New("month: ожидается 1..12")
	}
	if in.Hour < 0 || in.Hour > 23 {
		return errors.New("hour: ожидается 0..23")
	}
	return nil
}

func fieldByJSON(in inference.SimInput, name string) float64 {
	switch name {
	case "pm25_now":
		return in.PM25Now
	case "pm25_delta_6h":
		return in.PM25Delta6h
	case "pm10_now":
		return in.PM10Now
	case "temperature_c":
		return in.TempC
	case "wind_speed_ms":
		return in.WindSpeed
	case "wind_dir_deg":
		return in.WindDirDeg
	case "pressure_hpa":
		return in.PressureHPa
	case "humidity_pct":
		return in.HumidityPct
	}
	return 0
}