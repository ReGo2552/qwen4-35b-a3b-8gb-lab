package inference

import "math"

// predictRaw обходит все деревья модели и суммирует выходы листьев.
// Сравнение и суммирование — в float64 поверх init_score (та же семантика,
// что у предсказания LightGBM из Python на float64-матрице).
func (b *Bundle) predictRaw(modelName string, x []float64) (float64, error) {
	m, ok := b.Models[modelName]
	if !ok {
		return 0, errUnknownModel(modelName)
	}
	if len(x) != len(b.FeatureNames) {
		return 0, errBadLen(len(x), len(b.FeatureNames))
	}
	sum := m.InitScore
	for i := range m.Trees {
		sum += walk(&m.Trees[i].Structure, x)
	}
	return sum, nil
}

func walk(n *node, x []float64) float64 {
	if n.LeftChild == nil && n.RightChild == nil {
		return n.LeafValue
	}
	if n.SplitFeature == nil {
		return 0
	}
	if n.DecisionType != "" && n.DecisionType != "<=" {
		// Бандл ожидает только "<="; на всякий случай трактуем как <=.
		return walk(n.LeftChild, x)
	}
	v := x[*n.SplitFeature]
	branch := n.RightChild
	if math.IsNaN(v) {
		if n.DefaultLeft {
			branch = n.LeftChild
		}
	} else if v <= n.Threshold {
		branch = n.LeftChild
	}
	if branch == nil {
		return 0
	}
	return walk(branch, x)
}

func sigmoid(z float64) float64 {
	if z >= 0 {
		return 1 / (1 + math.Exp(-z))
	}
	e := math.Exp(z)
	return e / (1 + e)
}

// Predict считает все 4 выхода модели по вектору признаков.
func (b *Bundle) Predict(x []float64) (*Prediction, error) {
	reg6, err := b.predictRaw("reg6", x)
	if err != nil {
		return nil, err
	}
	reg24, err := b.predictRaw("reg24", x)
	if err != nil {
		return nil, err
	}
	nmu6, err := b.predictRaw("nmu6", x)
	if err != nil {
		return nil, err
	}
	nmu24, err := b.predictRaw("nmu24", x)
	if err != nil {
		return nil, err
	}
	return &Prediction{
		PredPM25_6h:  math.Max(0, reg6),
		PredPM25_24h: math.Max(0, reg24),
		ProbNMU_6h:   sigmoid(nmu6),
		ProbNMU_24h:  sigmoid(nmu24),
	}, nil
}

// Prediction — итоговые предсказания симулятора/parity.
type Prediction struct {
	PredPM25_6h  float64 `json:"pred_pm25_6h"`
	PredPM25_24h float64 `json:"pred_pm25_24h"`
	ProbNMU_6h   float64 `json:"prob_nmu_6h"`
	ProbNMU_24h  float64 `json:"prob_nmu_24h"`
}