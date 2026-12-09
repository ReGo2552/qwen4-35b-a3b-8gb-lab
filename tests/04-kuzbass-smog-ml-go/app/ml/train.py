"""Оркестратор ML-пайплайна: аудит -> EDA -> обучение -> артефакты."""
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

import data
import eda
import export
import models
from features import build_dataset

ART = export.ARTIFACTS_DIR


def main():
    t0 = time.time()
    frames, audits, city_ids, meta = data.load_all()
    names = {c["id"]: c["name_ru"] for c in meta["cities"]}
    print(f"[1/5] Данные загружены: {len(city_ids)} городов, "
          f"{sum(len(f) for f in frames.values())} строк")

    eda_summary = eda.build_eda(frames, city_ids, names)
    eda_summary["audit"] = audits
    eda_summary["meta"] = {"region": meta["region"], "timezone": meta["timezone"],
                           "period": meta["period"]}
    export.write_json(ART / "eda_summary.json", eda_summary)
    print("[2/5] eda_summary.json записан")

    ds = build_dataset(frames)
    print(f"      Датасет: {len(ds)} строк, сегменты: "
          f"{ds.segment.value_counts().to_dict()}")

    lgb_models, thresholds, best_iters, (train, val, test) = models.train_all(ds)
    print(f"[3/5] LightGBM обучены, лучшие итерации: {best_iters}")

    lin, _ = models.train_linear(ds)
    metrics = models.evaluate(lgb_models, lin, thresholds, test, city_ids)
    importance = models.feature_importance(lgb_models)
    print("[4/5] Метрики 2026:")
    for key in ("reg6", "reg24"):
        for approach, m in metrics[key]["overall"].items():
            print(f"      {key:6s} {approach:12s} MAE={m['mae']:.3f} "
                  f"RMSE={m['rmse']:.3f} R2={m['r2']:.4f}")

    test = test.copy()
    test["_pred_6h"] = models.lgb_predict(lgb_models, "reg6", test)
    test["_pred_24h"] = models.lgb_predict(lgb_models, "reg24", test)
    test["_prob_6h"] = models.lgb_predict(lgb_models, "nmu6", test)

    bundle = export.export_model_bundle(lgb_models, thresholds, best_iters,
                                        metrics, importance, ds, frames, names)
    export.write_json(ART / "model_bundle.json", bundle)
    export.write_json(ART / "backtest_2026.json", export.export_backtest(test, city_ids))
    export.write_json(ART / "parity_vectors.json", export.export_parity(test, lgb_models, city_ids))
    trees = sum(m["num_trees"] for m in bundle["models"].values())
    print(f"[5/5] Артефакты записаны ({trees} деревьев). Время: {time.time() - t0:.1f} c")


if __name__ == "__main__":
    main()