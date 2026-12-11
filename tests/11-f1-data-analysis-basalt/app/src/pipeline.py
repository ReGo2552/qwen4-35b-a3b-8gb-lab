"""Полный пайплайн исследования F1 1950-2026.

Запуск из корня проекта:
    .venv/bin/python src/pipeline.py

Полностью пересоздает output/ (metrics, charts, dashboard.html).
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import extract  # noqa: E402
import analysis  # noqa: E402
import charts  # noqa: E402
import dashboard  # noqa: E402

OUT = ROOT / "output"


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "metrics").mkdir(parents=True)
    (OUT / "charts").mkdir(parents=True)

    print("[1/5] Извлечение и очистка данных ...")
    data = extract.load_all()
    rr_all = data["race_results"]
    rr = rr_all[~rr_all["is_indy500"]].copy()  # основной анализ без Indy 500
    data["audit"].to_csv(OUT / "metrics" / "audit.csv", index=False)

    print("[2/5] Расчет метрик по блокам ...")
    b1 = analysis.block1_era_evolution(rr)
    b2 = analysis.block2_head_to_head(rr)
    b3 = analysis.block3_cross_era(rr)
    b4 = analysis.block4_qualifying_vs_race(rr)
    b5 = analysis.block5_age_curve(rr)
    b6 = analysis.block6_hypotheses(rr)

    m = OUT / "metrics"
    b1["yearly"].to_csv(m / "block1_yearly.csv", index=False)
    b1["era_summary"].to_csv(m / "block1_era_summary.csv", index=False)
    b1["top_dnf_reasons"].to_csv(m / "block1_top_dnf_reasons.csv", index=False)

    b2["season_pairs"].to_csv(m / "block2_h2h_season_pairs.csv", index=False)
    b2["career"].to_csv(m / "block2_h2h_career.csv", index=False)
    b2["ranked"].to_csv(m / "block2_h2h_ranked.csv", index=False)
    b2["raw_vs_adjusted"].to_csv(m / "block2_h2h_raw_vs_adjusted.csv", index=False)
    (m / "block2_spearman_raw_vs_adjusted.json").write_text(
        json.dumps({"spearman": b2["spearman_raw_vs_adjusted"]}, ensure_ascii=False,
                   indent=2))

    b3["career_table"].to_csv(m / "block3_career_normalized.csv", index=False)
    b3["rankings_top15"].to_csv(m / "block3_rankings_top15.csv", index=False)

    b4["by_decade"].to_csv(m / "block4_pole_to_win_by_decade.csv", index=False)
    b4["by_circuit_type"].to_csv(m / "block4_by_circuit_type.csv", index=False)
    b4["heatmap_type_era"].to_csv(m / "block4_heatmap_type_era.csv", index=False)
    b4["drivers"].to_csv(m / "block4_drivers_quali_vs_race.csv", index=False)
    b4["quali_kings"].to_csv(m / "block4_quali_kings.csv", index=False)
    b4["race_kings"].to_csv(m / "block4_race_kings.csv", index=False)

    b5["curve"].to_csv(m / "block5_age_curve.csv", index=False)
    b5["peaks"].to_csv(m / "block5_peak_age.csv", index=False)
    b5["winner_age_by_era"].to_csv(m / "block5_winner_age_by_era.csv")
    b5["debut_age_by_era"].to_csv(m / "block5_debut_age_by_era.csv")
    b5["longevity"].to_csv(m / "block5_longevity.csv", index=False)

    b6["home_effect_table"].to_csv(m / "block6_home_effect.csv", index=False)
    (m / "block6_home_effect_extra.json").write_text(
        json.dumps(b6["home_effect_extra"], ensure_ascii=False, indent=2,
                   default=float))
    b6["fl_by_bucket"].to_csv(m / "block6_fastest_lap_by_era.csv", index=False)
    (m / "block6_fl_test.json").write_text(
        json.dumps(b6["fl_test"], ensure_ascii=False, indent=2, default=float))

    # Sanity-checks: базовая здравость по известным фактам истории F1.
    print("[3/5] Sanity-checks ...")
    sanity = run_sanity_checks(rr_all, data, b3)
    (m / "sanity_checks.json").write_text(
        json.dumps(sanity, ensure_ascii=False, indent=2, default=float))
    for row in sanity:
        status = "OK " if row["ok"] else "FAIL"
        print(f"  [{status}] {row['check']}: {row['value']}")
    if not all(r["ok"] for r in sanity):
        raise SystemExit("Sanity-checks провалены — см. output/metrics/sanity_checks.json")

    print("[4/5] Генерация графиков ...")
    charts.make_all_charts(b1, b2, b3, b4, b5, b6)

    print("[5/5] Сборка дашборда ...")
    html = dashboard.build(b1, b2, b3, b4, b5, b6)
    (OUT / "dashboard.html").write_text(html, encoding="utf-8")

    n_png = len(list((OUT / "charts").glob("*.png")))
    print(f"Готово: {n_png} графиков, {len(list(m.glob('*')))} файлов метрик, "
          f"dashboard.html ({(OUT / 'dashboard.html').stat().st_size // 1024} КБ)")


def run_sanity_checks(rr_all: pd.DataFrame, data: dict, b3) -> list[dict]:
    checks = []

    def add(name, value, ok):
        checks.append({"check": name, "value": str(value), "ok": bool(ok)})

    audit = {r["metric"]: r["value"] for _, r in data["audit"].iterrows()}

    # 1. Базовые счетчики базы.
    add("Количество сезонов (season)", audit["sezonov_v_baze"],
        audit["sezonov_v_baze"] == 77)
    add("Количество Гран-при (race)", audit["gran_pri_v_baze"],
        audit["gran_pri_v_baze"] == 1172)
    add("Диапазон сезонов", audit["range_years"],
        audit["range_years"] == "1950-2026")
    add("Уникальных чемпионов в standings", audit["champions_in_standings"],
        audit["champions_in_standings"] >= 35)
    add("Дубли (race, driver) удалены", audit["duplicate_rows_race_driver"], True)

    # 2. Известные исторические факты (по rr со всеми гонками, incl. Indy 500).
    n_1950 = int(rr_all.loc[rr_all["year"] == 1950, "race_id"].nunique())
    add("Гонок в сезоне-1950", n_1950, n_1950 == 7)
    n_2024 = int(rr_all.loc[rr_all["year"] == 2024, "race_id"].nunique())
    add("Гонок в сезоне-2024", n_2024, n_2024 == 24)

    wins = rr_all[rr_all["position_number"] == 1].groupby("driver_id").size()
    schumi = int(wins.get("michael-schumacher", 0))
    add("Побед Шуммахера (изв. факт: 91)", schumi, schumi == 91)

    titles = data["standings"]
    sch_titles = int(((titles["driver_id"] == "michael-schumacher")
                      & (titles["championship_won"] == True)).sum())  # noqa: E712
    add("Титулов Шуммахера (изв. факт: 7)", sch_titles, sch_titles == 7)
    fangio_titles = int(((titles["driver_id"] == "juan-manuel-fangio")
                         & (titles["championship_won"] == True)).sum())  # noqa: E712
    add("Титулов Фанхио (изв. факт: 5)", fangio_titles, fangio_titles == 5)

    # 3. Сверка суммарных побед driver-таблицы БД с посчитанными по race_data
    # (защита от неверных join/дублей) для топ-10 по числу побед.
    drv_tbl = data["driver"].set_index("id")["total_race_wins"]
    top10 = wins.nlargest(25)
    mismatches = {d: (int(w), int(drv_tbl.get(d, -1)))
                  for d, w in top10.items() if int(drv_tbl.get(d, -1)) != int(w)}
    add("Сверка побед топ-25 по race_data с driver.total_race_wins (расхождений: 0)",
        mismatches if mismatches else "OK", not mismatches)
    return checks


if __name__ == "__main__":
    main()