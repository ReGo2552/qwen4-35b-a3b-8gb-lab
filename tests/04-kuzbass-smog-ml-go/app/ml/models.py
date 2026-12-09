"""Обучение 4 моделей LightGBM, бейзлайны и метрики на holdout 2026."""
import numpy as np
from sklearn.linear_model import Ridge, LogisticRegression
from sklearn.metrics import (mean_absolute_error, mean_squared_error, r2_score,
                             roc_auc_score, average_precision_score, f1_score,
                             precision_score, recall_score, confusion_matrix)
from sklearn.preprocessing import StandardScaler
import lightgbm as lgb

from features import FEATURE_NAMES

LGB_PARAMS = dict(
    n_estimators=200, learning_rate=0.05, max_depth=6, num_leaves=31,
    min_child_samples=40, feature_fraction=1.0, bagging_fraction=1.0,
    bagging_freq=0, random_state=42, verbose=-1,
)
SPECS = [
    ("reg6", "regression", "pm2_5_plus6h", 6),
    ("reg24", "regression", "pm2_5_plus24h", 24),
    ("nmu6", "binary", "pm2_5_plus6h", 6),
    ("nmu24", "binary", "pm2_5_plus24h", 24),
]


def _split(ds):
    return (ds[ds.segment == "train"], ds[ds.segment == "val"], ds[ds.segment == "test"])


def train_all(ds):
    train, val, test = _split(ds)
    X = {name: tr[FEATURE_NAMES].values for name, tr in
         (("train", train), ("val", val), ("test", test))}
    models, thresholds, best_iters = {}, {}, {}
    for name, kind, target, h in SPECS:
        y = {k: (tr[target].values if kind == "regression"
                 else (tr[target].values >= 25.0).astype(int))
             for k, tr in (("train", train), ("val", val), ("test", test))}
        params = dict(LGB_PARAMS)
        params["objective"] = "regression_l1" if kind == "regression" else "binary"
        booster = lgb.LGBMRegressor(**params) if kind == "regression" \
            else lgb.LGBMClassifier(**params)
        booster.fit(X["train"], y["train"], eval_set=[(X["val"], y["val"])],
                    callbacks=[lgb.early_stopping(30, verbose=False),
                               lgb.log_evaluation(0)])
        models[name] = booster
        best = int(booster.best_iteration_ or LGB_PARAMS["n_estimators"])
        best_iters[name] = best
        if kind == "binary":
            prob = booster.predict_proba(X["val"])[:, 1]
            grid = np.linspace(0.05, 0.95, 91)
            f1s = [f1_score(y["val"], prob >= t) for t in grid]
            thresholds[name] = float(grid[int(np.argmax(f1s))])
    return models, thresholds, best_iters, (train, val, test)


def train_linear(ds):
    train, val, test = _split(ds)
    lin = {}
    for name, kind, target, h in SPECS:
        y_tr = train[target].values
        if kind == "regression":
            m = Ridge(alpha=1.0)
        else:
            m = LogisticRegression(max_iter=2000)
        scaler = StandardScaler().fit(train[FEATURE_NAMES].values)
        m.fit(scaler.transform(train[FEATURE_NAMES].values),
              y_tr if kind == "regression" else (y_tr >= 25.0).astype(int))
        lin[name] = (m, scaler)
    return lin, (train, val, test)


def apply_linear(lin, name, df):
    m, scaler = lin[name]
    z = scaler.transform(df[FEATURE_NAMES].values)
    if name.startswith("reg"):
        return np.maximum(0.0, m.predict(z))
    return m.predict_proba(z)[:, 1]


def lgb_predict(models, name, df):
    m = models[name]
    if name.startswith("reg"):
        return np.maximum(0.0, m.predict(df[FEATURE_NAMES].values))
    return m.predict_proba(df[FEATURE_NAMES].values)[:, 1]


def reg_metrics(actual, pred):
    return {
        "mae": round(float(mean_absolute_error(actual, pred)), 4),
        "rmse": round(float(np.sqrt(mean_squared_error(actual, pred))), 4),
        "r2": round(float(r2_score(actual, pred)), 4),
    }


def clf_metrics(actual, prob, threshold):
    pred = (prob >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(actual, pred, labels=[0, 1]).ravel()
    return {
        "roc_auc": round(float(roc_auc_score(actual, prob)), 4),
        "pr_auc": round(float(average_precision_score(actual, prob)), 4),
        "f1": round(float(f1_score(actual, pred)), 4),
        "precision": round(float(precision_score(actual, pred, zero_division=0)), 4),
        "recall": round(float(recall_score(actual, pred, zero_division=0)), 4),
        "confusion_matrix": [[int(tn), int(fp)], [int(fn), int(tp)]],
        "threshold": round(float(threshold), 4),
    }


def evaluate(models, lin, thresholds, test, city_ids):
    actual = {h: test[f"pm2_5_plus{h}h"].values for h in (6, 24)}
    y_bin = {h: (test[f"pm2_5_plus{h}h"].values >= 25.0).astype(int) for h in (6, 24)}
    rows = {}
    for h, name in ((6, "reg6"), (24, "reg24")):
        preds = {
            "persistence": test["pm2_5"].values,
            "linear": apply_linear(lin, name, test),
            "lightgbm": lgb_predict(models, name, test),
        }
        rows[f"reg{h}"] = {
            "overall": {k: reg_metrics(actual[h], p) for k, p in preds.items()},
            "by_city": {c: {k: reg_metrics(actual[h][test.city.values == c],
                                            p[test.city.values == c])
                            for k, p in preds.items()} for c in city_ids},
        }
    for h, name in ((6, "nmu6"), (24, "nmu24")):
        preds = {
            "linear": apply_linear(lin, name, test),
            "lightgbm": lgb_predict(models, name, test),
        }
        rows[f"nmu{h}"] = {
            "overall": {k: clf_metrics(y_bin[h], p, thresholds[name])
                        for k, p in preds.items()},
            "by_city": {c: {k: clf_metrics(y_bin[h][test.city.values == c],
                                            p[test.city.values == c],
                                            thresholds[name])
                            for k, p in preds.items()} for c in city_ids},
        }
    return rows


def feature_importance(models):
    imp = models["reg6"].booster_.feature_importance(importance_type="gain")
    pairs = sorted(zip(FEATURE_NAMES, imp), key=lambda x: x[1], reverse=True)
    total = sum(v for _, v in pairs) or 1.0
    return [{"feature": f, "gain": round(float(v), 2),
             "share": round(float(v) / total, 4)} for f, v in pairs[:15]]