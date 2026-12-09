package inference

import "math"

// SimInput — параметры живого симулятора (интерактив дашборда).
type SimInput struct {
	City         string  `json:"city"`
	PM25Now      float64 `json:"pm25_now"`
	PM25Delta6h  float64 `json:"pm25_delta_6h"`
	PM10Now      float64 `json:"pm10_now"`
	TempC        float64 `json:"temperature_c"`
	WindSpeed    float64 `json:"wind_speed_ms"`
	WindDirDeg   float64 `json:"wind_dir_deg"`
	PressureHPa  float64 `json:"pressure_hpa"`
	HumidityPct  float64 `json:"humidity_pct"`
	Month        int     `json:"month"`
	Hour         int     `json:"hour"`
}

const (
	calmThreshold = 2.0
	minPM25       = 0.0
)

// monthVal берёт m-е значение месячного профиля (month 1..12).
func monthVal(series []float64, month int) float64 {
	if month < 1 || month > 12 || len(series) < 12 {
		return 0
	}
	return series[month-1]
}

// dewPoint — приближение точки росы по формуле Магнуса (для симулятора).
func dewPoint(tempC, humidity float64) float64 {
	h := math.Max(humidity, 1) / 100.0
	a, b := 17.62, 243.12
	gamma := math.Log(h) + (a*tempC)/(b+tempC)
	return (b * gamma) / (a - gamma)
}

// BuildFeatures разворачивает параметры симулятора в полный 38-мерный вектор.
// Вторичные поля (лаги, роса, порывы, радиация...) восстанавливаются из пресета и
// медианных профилей города; это детерминированная реконструкция состояния.
func (b *Bundle) BuildFeatures(in SimInput) ([]float64, error) {
	prof, ok := b.City(in.City)
	if !ok {
		return nil, ErrUnknownCity
	}
	x := make([]float64, len(b.FeatureNames))
	set := func(name string, v float64) { x[b.featIndex[name]] = v }

	// Якоря PM2.5: t, t-6 (из дельты), t-24 (месячная медиана города).
	pNow := in.PM25Now
	p6 := math.Max(minPM25, in.PM25Now-in.PM25Delta6h)
	basePM := monthVal(prof.Monthly.PM25, in.Month)
	if basePM <= 0 {
		basePM = prof.PM25Median
	}
	p24 := basePM
	lerp := func(a, bb, w float64) float64 { return a + (bb-a)*w }
	lag3 := lerp(pNow, p6, 0.5)
	lag12 := lerp(p6, p24, 0.5)
	mean6 := (pNow + lag3 + p6) / 3
	mean24 := (pNow + lag12 + p24) / 3
	max6 := math.Max(pNow, math.Max(lag3, p6))
	max24 := math.Max(max6, math.Max(lag12, p24))
	std6 := math.Abs(pNow-mean6)*0.8 + math.Abs(p6-mean6)*0.5
	std24 := math.Abs(pNow-mean24)*0.7 + math.Abs(p24-mean24)*0.5

	set("pm2_5", pNow)
	set("pm2_5_lag1h", pNow)
	set("pm2_5_lag3h", lag3)
	set("pm2_5_lag6h", p6)
	set("pm2_5_lag12h", lag12)
	set("pm2_5_lag24h", p24)
	set("pm2_5_mean6h", mean6)
	set("pm2_5_mean24h", mean24)
	set("pm2_5_max6h", max6)
	set("pm2_5_max24h", max24)
	set("pm2_5_std6h", std6)
	set("pm2_5_std24h", std24)
	set("pm2_5_delta3h", pNow-lag3)
	set("pm2_5_delta24h", pNow-p24)
	set("pm25_over_pm10", pNow/(in.PM10Now+1e-3))
	set("pm10", in.PM10Now)

	// Погода: текущие значения из симулятора, вторичные — из профиля города.
	dew := dewPoint(in.TempC, in.HumidityPct)
	tempLag6 := in.TempC + 0.5*(monthVal(prof.Monthly.Temp, in.Month)-in.TempC)
	set("temperature_2m", in.TempC)
	set("temperature_lag6h", tempLag6)
	set("relative_humidity_2m", in.HumidityPct)
	set("dew_point_2m", dew)
	set("dew_point_spread", in.TempC-dew)
	set("surface_pressure", in.PressureHPa)
	set("pressure_delta_6h", 0)
	setWind(x, b.featIndex, in.WindSpeed, in.WindDirDeg)
	set("wind_gusts_10m", in.WindSpeed*1.4+3)
	set("cloud_cover", prof.CloudMedian)
	set("precipitation", 0)
	set("snow_depth", monthVal(prof.Monthly.Snow, in.Month))
	set("shortwave_radiation", radiation(in.Month, in.Hour,
		monthVal(prof.Monthly.Radiation, in.Month)))

	setCalendar(x, b.featIndex, in.Month, in.Hour)
	set("city_id", float64(b.CityIndex[in.City]))
	return x, nil
}

func setWind(x []float64, idx map[string]int, speed, dirDeg float64) {
	rad := dirDeg * math.Pi / 180
	set := func(name string, v float64) { x[idx[name]] = v }
	set("wind_speed_10m", speed)
	set("wind_u", -speed*math.Sin(rad))
	set("wind_v", -speed*math.Cos(rad))
	calm := 0.0
	if speed < calmThreshold {
		calm = 1
	}
	set("calm_flag", calm)
}

func setCalendar(x []float64, idx map[string]int, month, hour int) {
	set := func(name string, v float64) { x[idx[name]] = v }
	ha := 2 * math.Pi * float64(hour) / 24
	ma := 2 * math.Pi * float64(month) / 12
	set("hour_sin", math.Sin(ha))
	set("hour_cos", math.Cos(ha))
	set("month_sin", math.Sin(ma))
	set("month_cos", math.Cos(ma))
	heat := 0.0
	if month == 10 || month == 11 || month == 12 || month <= 4 {
		heat = 1
	}
	set("is_heating_season", heat)
}

// radiation — суточная формарадиации с учётом месячного уровня.
func radiation(month, hour int, monthMean float64) float64 {
	if monthMean <= 0 {
		return 0
	}
	// Нормируем синусоиду 3..18 часов до единичной площади под графиком.
	h := float64(hour)
	daily := math.Max(0, math.Sin(math.Pi*(h-3)/15))
	area := 0.0
	for i := 0; i < 24; i++ {
		area += math.Max(0, math.Sin(math.Pi*(float64(i)-3)/15))
	}
	if area == 0 {
		return 0
	}
	return monthMean * daily * 24 / area
}