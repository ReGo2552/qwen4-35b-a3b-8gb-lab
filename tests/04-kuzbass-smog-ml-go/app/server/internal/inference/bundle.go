// Package inference реализует честный обход деревьев LightGBM на чистом Go.
package inference

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
)

type node struct {
	SplitFeature *int    `json:"split_feature"`
	Threshold    float64 `json:"threshold"`
	DecisionType string  `json:"decision_type"`
	DefaultLeft  bool    `json:"default_left"`
	LeafValue    float64 `json:"leaf_value"`
	LeftChild    *node   `json:"left_child"`
	RightChild   *node   `json:"right_child"`
}

type model struct {
	Kind      string `json:"kind"`
	InitScore float64
	NumTrees  int    `json:"num_trees"`
	Trees     []tree `json:"trees"`
}

type tree struct {
	Structure node `json:"tree_structure"`
}

type cityProfile struct {
	NameRu         string    `json:"name_ru"`
	PM25Median     float64   `json:"pm2_5_median"`
	PM10Median     float64   `json:"pm10_median"`
	TempMedian     float64   `json:"temp_median"`
	PressureMedian float64   `json:"pressure_median"`
	HumidityMedian float64   `json:"humidity_median"`
	DewMedian      float64   `json:"dew_median"`
	WindMedian     float64   `json:"wind_median"`
	WindDirMedian  float64   `json:"wind_dir_median"`
	CloudMedian    float64   `json:"cloud_median"`
	Monthly        monthlyProfile `json:"monthly"`
}

type monthlyProfile struct {
	PM25       []float64 `json:"pm2_5"`
	Temp       []float64 `json:"temperature_2m"`
	Pressure   []float64 `json:"surface_pressure"`
	Snow       []float64 `json:"snow_depth"`
	Radiation  []float64 `json:"shortwave_radiation"`
}

// Bundle — целиком загруженный model_bundle.json.
type Bundle struct {
	FeatureNames []string             `json:"feature_names"`
	CityIndex    map[string]int       `json:"city_index"`
	CityProfiles map[string]cityProfile `json:"city_profiles"`
	Models       map[string]model     `json:"models"`
	Thresholds   map[string]float64   `json:"thresholds"`

	featIndex map[string]int
}

func (m *model) UnmarshalJSON(data []byte) error {
	type raw struct {
		Kind      string  `json:"kind"`
		InitScore float64 `json:"init_score"`
		NumTrees  int     `json:"num_trees"`
		Trees     []tree  `json:"trees"`
	}
	var r raw
	if err := json.Unmarshal(data, &r); err != nil {
		return err
	}
	m.Kind, m.InitScore, m.NumTrees, m.Trees = r.Kind, r.InitScore, r.NumTrees, r.Trees
	return nil
}

func LoadBundle(path string) (*Bundle, error) {
	data, err := os.ReadFile(filepath.Clean(path))
	if err != nil {
		return nil, fmt.Errorf("чтение бандла: %w", err)
	}
	b := &Bundle{}
	if err := json.Unmarshal(data, b); err != nil {
		return nil, fmt.Errorf("разбор бандла: %w", err)
	}
	b.featIndex = make(map[string]int, len(b.FeatureNames))
	for i, name := range b.FeatureNames {
		b.featIndex[name] = i
	}
	if len(b.Models) != 4 {
		return nil, fmt.Errorf("ожидалось 4 модели, получено %d", len(b.Models))
	}
	for name, m := range b.Models {
		if m.NumTrees != len(m.Trees) {
			return nil, fmt.Errorf("модель %s: num_trees != len(trees)", name)
		}
	}
	return b, nil
}

func (b *Bundle) FeatureIndex(name string) (int, bool) {
	i, ok := b.featIndex[name]
	return i, ok
}

func (b *Bundle) City(id string) (cityProfile, bool) {
	p, ok := b.CityProfiles[id]
	return p, ok
}

func (b *Bundle) TreeCount() int {
	n := 0
	for _, m := range b.Models {
		n += m.NumTrees
	}
	return n
}