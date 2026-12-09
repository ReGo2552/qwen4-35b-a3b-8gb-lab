"""Автотесты ML-пайплайна: отсутствие утечек, качество, валидность артефактов."""
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))

import data
import features as F

ART = Path(__file__).resolve().parent.parent / "artifacts"


@pytest.fixture(scope="module")
def frames():
    fr, audits, city_ids, meta = data.load_all()
    return fr, audits, city_ids


def test_data_grid_continuous(frames):
    fr, audits, _ = frames
    for cid, df in fr.items():
        a = audits[cid]
        assert a["grid_continuous_hourly"], cid
        assert a["duplicate_times"] == 0
        assert not a["nan_counts"], f"{cid}: пропуски {a['nan_counts']}"
        assert len(df) == 34320


def test_lags_and_windows_no_leakage(frames):
    """Лаги/окна смотрят только в прошлое, считаются внутри города."""
    fr, _, _ = frames
    cid = "kemerovo"
    df = fr[cid]
    feat = F.build_features(df, cid)
    pm = df["pm2_5"].reset_index(drop=True)
    assert np.allclose(feat["pm2_5_lag1h"].iloc[1:].values, pm.iloc[:-1].values)
    assert np.allclose(feat["pm2_5_lag24h"].iloc[24:].values, pm.iloc[:-24].values)
    # окно mean6h в момент t = среднее по t-6..t-1 (без текущего часа)
    t = 100
    assert feat["pm2_5_mean6h"].iloc[t] == pytest.approx(pm.iloc[t - 6:t].mean())
    assert feat["pm2_5_max24h"].iloc[t] == pytest.approx(pm.iloc[t - 24:t].max())
    # разрыв между городами: лаг не «перетекает»
    other = F.build_features(fr["belovo"], "belovo")
    assert not np.allclose(feat["pm2_5_lag1h"].iloc[1:].values[:10],
                           other["pm2_5"].values[:10])


def test_no_target_leakage_across_splits(frames):
    fr, _, _ = frames
    ds = F.build_dataset(fr)
    seg = ds["time"].map(F.segment_of)
    for h in (6, 24):
        tgt_seg = ds["time"].add(pd.Timedelta(hours=h)).map(F.segment_of)
        bad = ds[(tgt_seg != seg) & (seg != "none")]
        assert bad.empty, f"таргет +{h}ч выходит за сегмент: {bad['time'].head()}"
    # таргет = pm2_5(t+h), а не значение в t
    row = ds.iloc[1000]
    assert row["pm2_5_plus6h"] == pytest.approx(
        fr[row["city"]].set_index("time").loc[
            row["time"] + pd.Timedelta(hours=6), "pm2_5"])


def test_lightgbm_beats_persistence():
    with open(ART / "model_bundle.json", encoding="utf-8") as fh:
        bundle = json.load(fh)
    for key in ("reg6", "reg24"):
        o = bundle["metrics_2026"][key]["overall"]
        assert o["lightgbm"]["mae"] < o["persistence"]["mae"], key
        for city in bundle["city_index"]:
            bc = bundle["metrics_2026"][key]["by_city"][city]
            assert bc["lightgbm"]["mae"] < bc["persistence"]["mae"], (key, city)


def _reject_constants(x):
    raise ValueError(f"недопустимая константа JSON: {x}")


def test_artifacts_valid_and_complete():
    for name in ("eda_summary.json", "model_bundle.json",
                 "backtest_2026.json", "parity_vectors.json"):
        path = ART / name
        assert path.exists(), name
        obj = json.loads(path.read_text(encoding="utf-8"), parse_constant=_reject_constants)
        assert obj, name

    eda = json.loads((ART / "eda_summary.json").read_text(encoding="utf-8"))
    assert set(eda["cities"]) == {"kemerovo", "novokuznetsk", "prokopyevsk", "belovo"}
    for c, e in eda["cities"].items():
        assert len(e["wind_rose"]["sectors"]) == 16
        assert len(e["seasonality"]["months"]) == 12
        assert len(e["diurnal"]["hours"]) == 24
        assert 1 <= len(e["top_episodes"]) <= 10
        for ep in e["top_episodes"]:
            assert ep["pm2_5_peak"] >= 35.0

    bundle = json.loads((ART / "model_bundle.json").read_text(encoding="utf-8"))
    assert len(bundle["feature_names"]) == 38
    for name, model in bundle["models"].items():
        assert model["num_trees"] > 0 and len(model["trees"]) == model["num_trees"]
    for name, thr in bundle["thresholds"].items():
        assert 0.0 < thr < 1.0, name

    bt = json.loads((ART / "backtest_2026.json").read_text(encoding="utf-8"))
    for cid, series in bt["cities"].items():
        for col in ("actual_6h", "actual_24h", "pred_6h", "pred_24h", "naive",
                    "prob_nmu_6h", "temp", "wind_speed", "hour_offsets"):
            assert len(series[col]) == series["n"], (cid, col)
        assert all(0.0 <= p <= 1.0 for p in series["prob_nmu_6h"])
        # факт на горизонте должен честно отличаться от наивного персистенса
        diff = sum(1 for a, n in zip(series["actual_6h"], series["naive"]) if a != n)
        assert diff > 0.5 * series["n"], f"{cid}: факт и naive совпадают слишком часто"
        mae_lgb = sum(abs(p - a) for p, a in zip(series["pred_6h"], series["actual_6h"])) / series["n"]
        mae_nv = sum(abs(p - a) for p, a in zip(series["naive"], series["actual_6h"])) / series["n"]
        assert mae_lgb < mae_nv, f"{cid}: LightGBM не бьёт naive на бэктест-ряде"

    parity = json.loads((ART / "parity_vectors.json").read_text(encoding="utf-8"))
    assert len(parity["rows"]) == 25
    for row in parity["rows"]:
        assert len(row["features"]) == 38
        assert all(math.isfinite(v) for v in row["features"])
        for k in ("pred_pm25_6h", "pred_pm25_24h", "prob_nmu_6h", "prob_nmu_24h"):
            assert math.isfinite(row[k]) and row[k] >= 0