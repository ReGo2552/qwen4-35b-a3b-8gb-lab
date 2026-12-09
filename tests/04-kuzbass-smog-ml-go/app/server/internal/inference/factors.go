package inference

import "math"

// FactorImpact — вклад одного фактора в прогноз PM2.5 (+6ч).
type FactorImpact struct {
	Key        string  `json:"key"`
	Label      string  `json:"label"`
	Unit       string  `json:"unit"`
	Current    float64 `json:"current"`
	Baseline   float64 `json:"baseline"`
	Effect     float64 `json:"effect"`
}

// FactorContributions считает, на сколько мкг/м³ меняется прогноз +6ч, если
// каждый ключевой параметр вернуть к базовой медиане города (остальные поля —
// текущие). Effect > 0: текущее значение фактора поднимает прогноз.
func (b *Bundle) FactorContributions(in SimInput) ([]FactorImpact, error) {
	base, err := b.BuildFeatures(in)
	if err != nil {
		return nil, err
	}
	basePred, err := b.Predict(base)
	if err != nil {
		return nil, err
	}
	prof, _ := b.City(in.City)
	basePM := monthVal(prof.Monthly.PM25, in.Month)
	if basePM <= 0 {
		basePM = prof.PM25Median
	}
	// «Время года к базовой медиане» — самый чистый месяц города по PM2.5.
	cleanMonth := 1
	bestPM := math.Inf(1)
	for i, v := range prof.Monthly.PM25 {
		if v > 0 && v < bestPM {
			bestPM = v
			cleanMonth = i + 1
		}
	}
	baseTemp := monthVal(prof.Monthly.Temp, in.Month)
	if baseTemp == 0 {
		baseTemp = prof.TempMedian
	}
	cases := []FactorImpact{
		{"pm25", "PM2.5 сейчас", "мкг/м³", in.PM25Now, basePM, 0},
		{"wind", "Скорость ветра", "м/с", in.WindSpeed, prof.WindMedian, 0},
		{"temp", "Температура", "°C", in.TempC, baseTemp, 0},
		{"pressure", "Давление", "гПа", in.PressureHPa, prof.PressureMedian, 0},
		{"humidity", "Влажность", "%", in.HumidityPct, prof.HumidityMedian, 0},
		{"season", "Месяц (сезон)", "", float64(in.Month), float64(cleanMonth), 0},
	}
	for i := range cases {
		mod := in
		switch cases[i].Key {
		case "pm25":
			mod.PM25Now = cases[i].Baseline
			mod.PM25Delta6h = 0
		case "wind":
			mod.WindSpeed = cases[i].Baseline
			mod.WindDirDeg = prof.WindDirMedian
		case "temp":
			mod.TempC = cases[i].Baseline
			mod.HumidityPct = math.Max(mod.HumidityPct, 5)
		case "pressure":
			mod.PressureHPa = cases[i].Baseline
		case "humidity":
			mod.HumidityPct = cases[i].Baseline
		case "season":
			mod.Month = cleanMonth
		}
		x, err := b.BuildFeatures(mod)
		if err != nil {
			return nil, err
		}
		p, err := b.Predict(x)
		if err != nil {
			return nil, err
		}
		cases[i].Effect = basePred.PredPM25_6h - p.PredPM25_6h
	}
	return cases, nil
}

// RiskStatus — категориальный статус риска НМУ по прогнозу.
func RiskStatus(pred6, prob6 float64) string {
	switch {
	case prob6 >= 0.7 || pred6 >= 35:
		return "НМУ"
	case prob6 >= 0.4 || pred6 >= 25:
		return "Повышенный риск"
	case pred6 >= 15:
		return "Умеренно"
	default:
		return "Чисто"
	}
}