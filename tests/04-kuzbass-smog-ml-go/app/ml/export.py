"""Экспорт JSON-артефактов для Go-инференса: деревья, метрики, бэктест, parity."""
import json
from pathlib import Path

import numpy as np

from features import FEATURE_NAMES, CITY_ORDER

ARTIFACTS_DIR = Path(__file__).resolve().parent.parent / "artifacts"


def prune_node(node):
    if "leaf_value" in node:
        return {"leaf_value": node["leaf_value"]}
    return {
        "split_feature": int(node["split_feature"]),
        "threshold": float(node["threshold"]),
        "decision_type": node.get("decision_type", "<="),
        "default_left": bool(node["default_left"]),
        "left_child": prune_node(node["left_child"]),
        "right_child": prune_node(node["right_child"]),
    }


def prune_dump(dump, best_iteration):
    trees = []
    for ti in dump["tree_info"][:best_iteration]:
        trees.append({"tree_structure": prune_node(ti["tree_structure"])})
    return trees


def tree_sum(node, x):
    if "leaf_value" in node:
        return node["leaf_value"]
    v = x[node["split_feature"]]
    if np.isnan(v):
        branch = node["left_child"] if node["default_left"] else node["right_child"]
    else:
        branch = node["left_child"] if v <= node["threshold"] else node["right_child"]
    return tree_sum(branch, x)


def init_score_for(booster, trees, sample_x, raw):
    """init_score = raw - сумма листьев; проверяем константность и сохраняем."""
    sums = np.array([tree_sum(t["tree_structure"], x) for t in trees for x in sample_x]
                    ).reshape(len(trees), len(sample_x)).sum(axis=0)
    diff = raw[: len(sample_x)] - sums
    assert float(np.ptp(diff)) < 1e-6, f"init_score не константен: ptp={np.ptp(diff)}"
    return float(np.median(diff))


def export_model_bundle(models, thresholds, best_iters, metrics, importance,
                        ds, frames, city_names):
    bundle = {"feature_names": FEATURE_NAMES, "city_index": {c: i for i, c in enumerate(CITY_ORDER)},
              "city_profiles": {}, "models": {}, "thresholds": thresholds,
              "metrics_2026": metrics, "feature_importance": importance}
    for name, booster in models.items():
        best = best_iters[name]
        dump = booster.booster_.dump_model()
        trees = prune_dump(dump, best)
        sample = ds[ds.segment == "train"].head(64)
        raw = booster.booster_.predict(sample[FEATURE_NAMES].values,
                                       raw_score=True,
                                       num_iteration=best)
        init = init_score_for(booster, trees, sample[FEATURE_NAMES].values, raw)
        bundle["models"][name] = {
            "kind": "regression" if name.startswith("reg") else "binary",
            "init_score": init,
            "num_trees": len(trees),
            "trees": trees,
        }
    for cid in CITY_ORDER:
        bundle["city_profiles"][cid] = _city_profile(frames[cid], city_names[cid])
    return bundle


def _city_profile(sub, name_ru):
    m = sub.assign(month=sub["time"].dt.month).groupby("month")
    monthly = {}
    for col in ("pm2_5", "temperature_2m", "surface_pressure", "snow_depth",
                "shortwave_radiation"):
        series = m[col].mean().reindex(range(1, 13)).fillna(0.0)
        monthly[col] = [round(float(v), 3) for v in series]
    return {
        "name_ru": name_ru,
        "pm2_5_median": round(float(sub["pm2_5"].median()), 2),
        "pm10_median": round(float(sub["pm10"].median()), 2),
        "temp_median": round(float(sub["temperature_2m"].median()), 2),
        "pressure_median": round(float(sub["surface_pressure"].median()), 1),
        "humidity_median": round(float(sub["relative_humidity_2m"].median()), 1),
        "dew_median": round(float(sub["dew_point_2m"].median()), 2),
        "wind_median": round(float(sub["wind_speed_10m"].median()), 2),
        "wind_dir_median": round(float(sub["wind_direction_10m"].median()), 1),
        "cloud_median": round(float(sub["cloud_cover"].median()), 1),
        "monthly": monthly,
    }


def export_backtest(test, city_ids):
    start = test["time"].min()
    out = {"start": start.strftime("%Y-%m-%dT%H:%M"), "step_hours": 1,
           "cities": {}}
    for cid in city_ids:
        sub = test[test.city == cid].sort_values("time")
        idx = ((sub["time"] - start).dt.total_seconds() / 3600).astype(int).to_numpy()
        assert idx[0] >= 0
        def col(name, nd=2):
            return [round(float(v), nd) for v in sub[name]]
        # actual_6h/actual_24h — реальный PM2.5 в момент t+6ч / t+24ч (таргеты),
        # naive — наивный прогноз-персистенс pm2_5(t), он НЕ совпадает с фактом.
        out["cities"][cid] = {
            "n": int(len(sub)),
            "hour_offsets": [int(v) for v in idx],
            "actual_6h": col("pm2_5_plus6h"),
            "actual_24h": col("pm2_5_plus24h"),
            "pred_6h": col("_pred_6h"),
            "pred_24h": col("_pred_24h"),
            "naive": col("pm2_5"),
            "prob_nmu_6h": col("_prob_6h", 4),
            "temp": col("temperature_2m", 1),
            "wind_speed": col("wind_speed_10m", 1),
        }
    return out


def select_parity_rows(test, per_city=7, min_gap_h=72):
    """25 строк 2026: экстремумы PM2.5, мороз, штиль, сильный ветер — с разрывом >= 72ч."""
    picked = []
    for cid in test.city.unique():
        sub = test[test.city == cid].copy()
        pm = sub["pm2_5"]
        z = (pm - pm.median()) / (pm.std() + 1e-9)
        cand_score = z.abs() + 0.5 * (sub["wind_speed_10m"] > 9).astype(float) \
            + 0.5 * (sub["temperature_2m"] < -20).astype(float) \
            + 0.4 * ((sub["wind_speed_10m"] < 1.5) & (sub["temperature_2m"] < -15)).astype(float)
        sub = sub.assign(_score=cand_score)
        chosen = []
        times = sub["time"].to_numpy()
        for i in sub.sort_values("_score", ascending=False).index:
            t = sub.at[i, "time"]
            if all(abs((t - ct).total_seconds()) >= min_gap_h * 3600 for ct in chosen):
                chosen.append(t)
            if len(chosen) == per_city:
                break
        picked.extend(sub[sub.time.isin(chosen)].index)
    return sorted(picked)[:25]


def export_parity(test, models, city_ids):
    rows_idx = select_parity_rows(test)
    sub = test.loc[rows_idx].sort_values(["city", "time"]).reset_index(drop=True)
    preds = {}
    for name in ("reg6", "reg24", "nmu6", "nmu24"):
        from models import lgb_predict
        preds[name] = lgb_predict(models, name, sub)
    out = []
    for i in range(len(sub)):
        row = sub.iloc[i]
        out.append({
            "city": row["city"],
            "time": row["time"].strftime("%Y-%m-%dT%H:%M"),
            "pm2_5_actual": round(float(row["pm2_5"]), 3),
            "features": [float(v) for v in row[FEATURE_NAMES]],
            "pred_pm25_6h": round(float(max(0.0, preds["reg6"][i])), 6),
            "pred_pm25_24h": round(float(max(0.0, preds["reg24"][i])), 6),
            "prob_nmu_6h": round(float(preds["nmu6"][i]), 6),
            "prob_nmu_24h": round(float(preds["nmu24"][i]), 6),
        })
    return {"tolerance": 1e-4, "rows": out}


def write_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, allow_nan=False)
    path.write_text(text, encoding="utf-8")
    return path