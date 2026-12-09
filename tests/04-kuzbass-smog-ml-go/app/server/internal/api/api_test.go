package api

import (
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"sync"
	"testing"
)

func newTestServer(t *testing.T) *Server {
	t.Helper()
	s, err := New(filepath.Join("..", "..", "..", "artifacts"))
	if err != nil {
		t.Fatalf("инициализация сервера: %v", err)
	}
	return s
}

func get(t *testing.T, h http.Handler, path string) *httptest.ResponseRecorder {
	t.Helper()
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, path, nil))
	return rec
}

func post(t *testing.T, h http.Handler, path, body string) *httptest.ResponseRecorder {
	t.Helper()
	rec := httptest.NewRecorder()
	r := httptest.NewRequest(http.MethodPost, path, strings.NewReader(body))
	h.ServeHTTP(rec, r)
	return rec
}

const goodPredict = `{"city":"kemerovo","pm25_now":45,"pm25_delta_6h":8,"pm10_now":90,` +
	`"temperature_c":-24,"wind_speed_ms":0.8,"wind_dir_deg":200,"pressure_hpa":1032,` +
	`"humidity_pct":96,"month":1,"hour":5}`

func TestHealthEndpoint(t *testing.T) {
	s := newTestServer(t)
	rec := get(t, s.Handler(), "/api/health")
	if rec.Code != http.StatusOK {
		t.Fatalf("код %d", rec.Code)
	}
	var body map[string]any
	if err := json.Unmarshal(rec.Body.Bytes(), &body); err != nil {
		t.Fatalf("невалидный JSON: %v", err)
	}
	if body["status"] != "ok" || body["models"].(float64) != 4 {
		t.Errorf("неожиданный health: %v", body)
	}
	cities, _ := body["cities"].([]any)
	if len(cities) != 4 {
		t.Errorf("ожидалось 4 города, получено %d", len(cities))
	}
}

func TestOverviewEndpoint(t *testing.T) {
	s := newTestServer(t)
	rec := get(t, s.Handler(), "/api/overview")
	if rec.Code != http.StatusOK {
		t.Fatalf("код %d", rec.Code)
	}
	var body map[string]any
	if err := json.Unmarshal(rec.Body.Bytes(), &body); err != nil {
		t.Fatalf("невалидный JSON: %v", err)
	}
	for _, key := range []string{"metrics_2026", "feature_names", "models",
		"city_profiles", "feature_importance"} {
		if _, ok := body[key]; !ok {
			t.Errorf("overview без ключа %s", key)
		}
	}
	models, _ := body["models"].(map[string]any)
	if len(models) != 4 {
		t.Fatalf("ожидалось 4 модели, получено %d", len(models))
	}
	for name, m := range models {
		mm, _ := m.(map[string]any)
		if _, ok := mm["trees"]; ok {
			t.Errorf("модель %s: в overview утекли деревья", name)
		}
		if _, ok := mm["num_trees"].(float64); !ok {
			t.Errorf("модель %s: нет num_trees", name)
		}
	}
}

func TestEdaEndpoint(t *testing.T) {
	s := newTestServer(t)
	rec := get(t, s.Handler(), "/api/eda?city=kemerovo")
	if rec.Code != http.StatusOK {
		t.Fatalf("код %d", rec.Code)
	}
	var body map[string]any
	json.Unmarshal(rec.Body.Bytes(), &body)
	rose, ok := body["wind_rose"].(map[string]any)
	if !ok || len(rose["sectors"].([]any)) != 16 {
		t.Errorf("роза ветров неполная: %v", body["wind_rose"])
	}
	bad := get(t, s.Handler(), "/api/eda?city=moscow")
	if bad.Code != http.StatusBadRequest {
		t.Errorf("неизвестный город должен давать 400, получено %d", bad.Code)
	}
	missing := get(t, s.Handler(), "/api/eda")
	if missing.Code != http.StatusBadRequest {
		t.Errorf("город без параметра должен давать 400, получено %d", missing.Code)
	}
}

func TestBacktestEndpoint(t *testing.T) {
	s := newTestServer(t)
	rec := get(t, s.Handler(), "/api/backtest?city=novokuznetsk&from=2026-01-01&to=2026-01-31")
	if rec.Code != http.StatusOK {
		t.Fatalf("код %d", rec.Code)
	}
	var body struct {
		City   string    `json:"city"`
		Points []btPoint `json:"points"`
		Step   int       `json:"step"`
	}
	if err := json.Unmarshal(rec.Body.Bytes(), &body); err != nil {
		t.Fatalf("невалидный JSON: %v", err)
	}
	if body.City != "novokuznetsk" || len(body.Points) != 31*24 {
		t.Errorf("точек %d (ожидалось 744)", len(body.Points))
	}
	step := get(t, s.Handler(), "/api/backtest?city=belovo&from=2026-01-01&to=2026-01-31&step=6")
	var sb struct {
		Points []btPoint `json:"points"`
	}
	json.Unmarshal(step.Body.Bytes(), &sb)
	if len(sb.Points) != 31*24/6 {
		t.Errorf("прореживание step=6 дало %d точек", len(sb.Points))
	}
	for _, path := range []string{
		"/api/backtest?city=msk",
		"/api/backtest?city=kemerovo&from=не-дата",
		"/api/backtest?city=kemerovo&from=2026-03-01&to=2026-01-01",
		"/api/backtest?city=kemerovo&step=0",
	} {
		if rec := get(t, s.Handler(), path); rec.Code != http.StatusBadRequest {
			t.Errorf("%s: ожидался 400, получено %d", path, rec.Code)
		}
	}
}

func TestPredictEndpoint(t *testing.T) {
	s := newTestServer(t)
	rec := post(t, s.Handler(), "/api/predict", goodPredict)
	if rec.Code != http.StatusOK {
		t.Fatalf("код %d: %s", rec.Code, rec.Body.String())
	}
	var body struct {
		Prediction struct {
			PredPM25_6h float64 `json:"pred_pm25_6h"`
		} `json:"prediction"`
		RiskStatus string `json:"risk_status"`
		Factors    []map[string]any `json:"factors"`
	}
	if err := json.Unmarshal(rec.Body.Bytes(), &body); err != nil {
		t.Fatalf("невалидный JSON: %v", err)
	}
	if body.Prediction.PredPM25_6h <= 0 || len(body.Factors) != 6 {
		t.Errorf("странный ответ: %v", body)
	}
	if body.RiskStatus == "" {
		t.Error("пустой риск-статус")
	}
	// Морозный штиль с PM2.5=45 должен давать повышенный риск или НМУ.
	if body.RiskStatus != "НМУ" && body.RiskStatus != "Повышенный риск" {
		t.Errorf("ожидался высокий риск, получено %q", body.RiskStatus)
	}
}

func TestPredictEndpointErrors(t *testing.T) {
	s := newTestServer(t)
	cases := []struct {
		name, body string
	}{
		{"битый JSON", `{"city":`},
		{"неизвестный город", strings.Replace(goodPredict, "kemerovo", "msk", 1)},
		{"NaN в поле", strings.Replace(goodPredict, `"pm25_now":45`, `"pm25_now":1e999`, 1)},
		{"PM2.5 вне диапазона", strings.Replace(goodPredict, `"pm25_now":45`, `"pm25_now":-5`, 1)},
		{"ветер > 40", strings.Replace(goodPredict, `"wind_speed_ms":0.8`, `"wind_speed_ms":100`, 1)},
		{"месяц 13", strings.Replace(goodPredict, `"month":1`, `"month":13`, 1)},
		{"час 24", strings.Replace(goodPredict, `"hour":5`, `"hour":24`, 1)},
		{"пустой город", strings.Replace(goodPredict, `"city":"kemerovo"`, `"city":""`, 1)},
		{"лишнее поле", strings.TrimSuffix(goodPredict, "}") + `,"evil":1}`},
	}
	for _, c := range cases {
		rec := post(t, s.Handler(), "/api/predict", c.body)
		if rec.Code != http.StatusBadRequest {
			t.Errorf("%s: ожидался 400, получено %d (%s)", c.name, rec.Code, rec.Body.String())
		}
	}
}

// TestConcurrentRequests — 32 горутины под -race бьют в predict и backtest.
func TestConcurrentRequests(t *testing.T) {
	s := newTestServer(t)
	h := s.Handler()
	var wg sync.WaitGroup
	errs := make(chan string, 64)
	for i := 0; i < 32; i++ {
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			if i%2 == 0 {
				body := strings.Replace(goodPredict, `"city":"kemerovo"`,
					fmt.Sprintf("\"city\":\"%s\"", []string{"kemerovo", "novokuznetsk",
						"prokopyevsk", "belovo"}[i%4]), 1)
				rec := post(t, h, "/api/predict", body)
				if rec.Code != http.StatusOK {
					errs <- fmt.Sprintf("predict код %d", rec.Code)
				}
			} else {
				rec := get(t, h, fmt.Sprintf("/api/backtest?city=kemerovo&from=2026-01-01&to=2026-02-01&step=%d", 1+i%7))
				if rec.Code != http.StatusOK {
					errs <- fmt.Sprintf("backtest код %d", rec.Code)
				}
			}
		}(i)
	}
	wg.Wait()
	close(errs)
	for e := range errs {
		t.Error(e)
	}
}

func TestMaxBodyLimit(t *testing.T) {
	s := newTestServer(t)
	big := `{"city":"` + strings.Repeat("x", maxBodyBytes+10) + `"}`
	rec := post(t, s.Handler(), "/api/predict", big)
	if rec.Code != http.StatusBadRequest {
		t.Errorf("ограничение тела: ожидался 400, получено %d", rec.Code)
	}
}

