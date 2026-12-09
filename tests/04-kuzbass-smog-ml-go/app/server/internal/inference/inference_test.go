package inference

import (
	"encoding/json"
	"math"
	"os"
	"path/filepath"
	"testing"
)

type parityRow struct {
	City         string    `json:"city"`
	Time         string    `json:"time"`
	PM25Actual   float64   `json:"pm2_5_actual"`
	Features     []float64 `json:"features"`
	Pred6h       float64   `json:"pred_pm25_6h"`
	Pred24h      float64   `json:"pred_pm25_24h"`
	Prob6h       float64   `json:"prob_nmu_6h"`
	Prob24h      float64   `json:"prob_nmu_24h"`
}

type parityFile struct {
	Tolerance float64     `json:"tolerance"`
	Rows      []parityRow `json:"rows"`
}

func loadParity(t *testing.T) (*Bundle, parityFile) {
	t.Helper()
	bundlePath := filepath.Join("..", "..", "..", "artifacts", "model_bundle.json")
	parityPath := filepath.Join("..", "..", "..", "artifacts", "parity_vectors.json")
	b, err := LoadBundle(bundlePath)
	if err != nil {
		t.Fatalf("загрузка бандла: %v", err)
	}
	raw, err := os.ReadFile(filepath.Clean(parityPath))
	if err != nil {
		t.Fatalf("чтение parity_vectors.json: %v", err)
	}
	var pf parityFile
	if err := json.Unmarshal(raw, &pf); err != nil {
		t.Fatalf("разбор parity_vectors.json: %v", err)
	}
	return b, pf
}

// TestParityWithPython — cross-language parity: Go-обход деревьев обязан
// совпасть с Python/LightGBM на реальных строках теста 2026.
func TestParityWithPython(t *testing.T) {
	b, pf := loadParity(t)
	if len(pf.Rows) != 25 {
		t.Fatalf("ожидалось 25 parity-строк, получено %d", len(pf.Rows))
	}
	tol := 1e-4
	for i, row := range pf.Rows {
		pred, err := b.Predict(row.Features)
		if err != nil {
			t.Fatalf("строка %d (%s %s): %v", i, row.City, row.Time, err)
		}
		checks := []struct {
			name string
			goV  float64
			pyV  float64
		}{
			{"pred_pm25_6h", pred.PredPM25_6h, row.Pred6h},
			{"pred_pm25_24h", pred.PredPM25_24h, row.Pred24h},
			{"prob_nmu_6h", pred.ProbNMU_6h, row.Prob6h},
			{"prob_nmu_24h", pred.ProbNMU_24h, row.Prob24h},
		}
		for _, c := range checks {
			if math.Abs(c.goV-c.pyV) >= tol {
				t.Errorf("строка %d (%s %s) %s: go=%.6f py=%.6f |diff|=%.2e",
					i, row.City, row.Time, c.name, c.goV, c.pyV, math.Abs(c.goV-c.pyV))
			}
		}
	}
}

func TestBuildFeaturesSimulator(t *testing.T) {
	b, _ := loadParity(t)
	in := SimInput{City: "kemerovo", PM25Now: 45, PM25Delta6h: 8, PM10Now: 90,
		TempC: -24, WindSpeed: 0.8, WindDirDeg: 200, PressureHPa: 1032,
		HumidityPct: 96, Month: 1, Hour: 5}
	x, err := b.BuildFeatures(in)
	if err != nil {
		t.Fatalf("BuildFeatures: %v", err)
	}
	if len(x) != len(b.FeatureNames) {
		t.Fatalf("длина вектора %d != %d", len(x), len(b.FeatureNames))
	}
	for i, v := range x {
		if math.IsNaN(v) || math.IsInf(v, 0) {
			t.Fatalf("признак %s не валиден: %v", b.FeatureNames[i], v)
		}
	}
	idx := b.featIndex
	if x[idx["pm2_5"]] != 45 || x[idx["temperature_2m"]] != -24 ||
		x[idx["city_id"]] != 0 || x[idx["calm_flag"]] != 1 ||
		x[idx["is_heating_season"]] != 1 {
		t.Error("ключевые признаки симулятора построены неверно")
	}
	if _, err := b.BuildFeatures(SimInput{City: "msk"}); err != ErrUnknownCity {
		t.Errorf("неизвестный город должен давать ErrUnknownCity, получено %v", err)
	}
}

func TestFactorContributions(t *testing.T) {
	b, _ := loadParity(t)
	in := SimInput{City: "novokuznetsk", PM25Now: 60, PM25Delta6h: 10, PM10Now: 110,
		TempC: -25, WindSpeed: 0.5, WindDirDeg: 190, PressureHPa: 1035,
		HumidityPct: 95, Month: 1, Hour: 3}
	impacts, err := b.FactorContributions(in)
	if err != nil {
		t.Fatalf("FactorContributions: %v", err)
	}
	if len(impacts) != 6 {
		t.Fatalf("ожидалось 6 факторов, получено %d", len(impacts))
	}
	for _, f := range impacts {
		if math.IsNaN(f.Effect) {
			t.Errorf("фактор %s: NaN effect", f.Key)
		}
	}
	// Сильный ветер должен рассеивать: при сильном ветре эффект фактора ветра отрицателен.
	windy := in
	windy.WindSpeed = 12
	impacts, err = b.FactorContributions(windy)
	if err != nil {
		t.Fatalf("FactorContributions windy: %v", err)
	}
	for _, f := range impacts {
		if f.Key == "wind" && f.Effect >= 0 {
			t.Errorf("сильный ветер должен снижать прогноз: effect=%.3f", f.Effect)
		}
	}
}

func TestSigmoidAndRisk(t *testing.T) {
	if s := sigmoid(0); math.Abs(s-0.5) > 1e-12 {
		t.Errorf("sigmoid(0)=%v", s)
	}
	if s := sigmoid(-30); s < 0 || s > 1e-9 {
		t.Errorf("sigmoid(-30)=%v", s)
	}
	if s := sigmoid(30); s <= 0.999999 || s > 1 {
		t.Errorf("sigmoid(30)=%v", s)
	}
	cases := map[string]struct {
		pred, prob float64
		want       string
	}{
		"чисто": {5, 0.05, "Чисто"},
		"умеренно": {20, 0.2, "Умеренно"},
		"повышенный": {28, 0.5, "Повышенный риск"},
		"нму": {40, 0.8, "НМУ"},
	}
	for name, c := range cases {
		if got := RiskStatus(c.pred, c.prob); got != c.want {
			t.Errorf("%s: RiskStatus=%q, want %q", name, got, c.want)
		}
	}
}