"""Оркестратор пайплайна F1-анализа.

Запуск с нуля (полностью пересоздаёт output/):
    .venv/bin/python src/pipeline.py
"""
import json
import shutil
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (CHARTS_DIR, METRICS_DIR, OUT_DIR)  # noqa: E402
import extract  # noqa: E402
import analyze  # noqa: E402
import visualize as viz  # noqa: E402
from dashboard import build_dashboard  # noqa: E402

warnings.filterwarnings("ignore", category=FutureWarning)


def _fresh_output():
    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    METRICS_DIR.mkdir(parents=True)
    CHARTS_DIR.mkdir(parents=True)


def _save_metrics(R, df, audit):
    """Сохраняет ключевые таблицы метрик в CSV/JSON для сверки с отчётом."""
    yearly, struct, ages = R["b1"]
    yearly.to_csv(METRICS_DIR / "block1_yearly.csv", index=False)
    struct.to_csv(METRICS_DIR / "block1_dnf_structure.csv", index=False)
    ages.to_csv(METRICS_DIR / "block1_age_eras.csv", index=False)

    R["b2"]["h2h_per_driver"].to_csv(
        METRICS_DIR / "block2_h2h_per_driver.csv", index=False)
    R["b2"]["h2h_top_raw"].to_csv(
        METRICS_DIR / "block2_h2h_top_raw.csv", index=False)
    R["b2"]["h2h_top_iterative"].to_csv(
        METRICS_DIR / "block2_h2h_top_iterative.csv", index=False)

    R["b3"]["career"].to_csv(METRICS_DIR / "block3_career.csv", index=False)
    R["b3"]["top_modern_points"].to_csv(
        METRICS_DIR / "block3_top_modern_points.csv", index=False)
    R["b3"]["top_win_rate"].to_csv(
        METRICS_DIR / "block3_top_win_rate.csv", index=False)
    R["b3"]["era_comparison"].to_csv(
        METRICS_DIR / "block3_era_comparison.csv", index=False)

    R["b4"]["pole_by_year"].to_csv(METRICS_DIR / "block4_pole_by_year.csv",
                                   index=False)
    R["b4"]["pole_by_era"].to_csv(METRICS_DIR / "block4_pole_by_era.csv",
                                  index=False)
    R["b4"]["pole_by_circuit_type"].to_csv(
        METRICS_DIR / "block4_pole_by_circuit_type.csv", index=False)
    R["b4"]["pole_by_circuit"].to_csv(
        METRICS_DIR / "block4_pole_by_circuit.csv", index=False)
    R["b4"]["overtakers"].to_csv(METRICS_DIR / "block4_overtakers.csv",
                                 index=False)
    R["b4"]["qualifiers"].to_csv(METRICS_DIR / "block4_qualifiers.csv",
                                 index=False)

    R["b5"]["age_curve"].to_csv(METRICS_DIR / "block5_age_curve.csv",
                                index=False)
    R["b5"]["age_peaks"].to_csv(METRICS_DIR / "block5_age_peaks.csv",
                                index=False)
    R["b5"]["longevity"].to_csv(METRICS_DIR / "block5_longevity.csv",
                                index=False)

    R["b6_home"]["per_driver"].to_csv(
        METRICS_DIR / "block6_home_gp_per_driver.csv", index=False)
    R["b6_move"]["moves"].to_csv(METRICS_DIR / "block6_team_moves.csv",
                                 index=False)

    # сводка гипотез и ключевые стат-тесты (JSON)
    home = R["b6_home"]
    move = R["b6_move"]
    summary = {
        "audit": audit,
        "rows_clean": int(len(df)),
        "h2h_spearman_rho": float(R["b2"]["h2h_spearman_rho"]),
        "h2h_spearman_p": float(R["b2"]["h2h_spearman_p"]),
        "era_spearman_rho": float(R["b3"]["era_spearman_rho"]),
        "era_spearman_p": float(R["b3"]["era_spearman_p"]),
        "home_gp": {k: v for k, v in home.items()
                    if not isinstance(v, (pd.DataFrame, pd.Series))},
        "team_move": {k: v for k, v in move.items()
                      if not isinstance(v, (pd.DataFrame, pd.Series))},
    }
    (METRICS_DIR / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8")
    return summary


def _self_checks(df, R, audit):
    """Базовая здравость результатов на известных фактах истории F1."""
    checks = []

    # 1. Число сезонов и гонок
    n_seasons = df["year"].nunique()
    n_races = df["race_id"].nunique()
    checks.append(("сезонов 1950-2026 = 77", n_seasons == 77, n_seasons))
    checks.append(("гонок всего = 1172", n_races == audit["races_total"],
                   n_races))

    # 2. Дедупликация: нет дублей (race, driver)
    dup = df.duplicated(subset=["race_id", "driver_id"]).sum()
    checks.append(("нет дублей (race,driver)", dup == 0, int(dup)))

    # 3. Чемпионы/победители: число уникальных победителей гонок
    n_winners = df[df["finish_pos"] == 1]["driver_id"].nunique()
    checks.append(("победителей гонок > 50", n_winners > 50, n_winners))

    # 4. Hamilton — рекордсмен по победам (сверим с таблицей driver)
    drv = extract.load_drivers()
    top_win = drv.nlargest(1, "total_race_wins").iloc[0]
    ham = df[df["driver_id"] == "lewis-hamilton"]
    ham_wins = int((ham["finish_pos"] == 1).sum())
    checks.append(("Hamilton рекорд по победам",
                   top_win["driver_id"] == "lewis-hamilton",
                   f"{top_win['name']}={top_win['total_race_wins']}"))
    checks.append(("Hamilton wins в расчёте совпадают с driver-таблицей",
                   ham_wins == int(top_win["total_race_wins"]),
                   f"{ham_wins} vs {top_win['total_race_wins']}"))

    # 5. Очки: современная шкала применена корректно (победитель = 25).
    #    Сырые очки (raw_points) намеренно НЕ сравниваются: они включают
    #    бонусы за быстрый круг, двойные очки (Абу-Даби-2014) и дробные очки
    #    разделённых машин — это зафиксировано в аудите данных.
    career = R["b3"]["career"]
    win_rows = df[df["finish_pos"] == 1]
    checks.append(("победитель получает 25 совр. очков",
                   bool((win_rows["points_modern"] == 25).all()),
                   f"n={len(win_rows)}"))
    # двойные очки Абу-Даби-2014: сырые очки победителя именно этого GP = 50
    ad2014 = df[(df["year"] == 2014) & (df["finish_pos"] == 1)
                & (df["gp_name"] == "Abu Dhabi")]
    checks.append(("Абу-Даби-2014: двойные очки в raw_points (50)",
                   len(ad2014) > 0 and bool((ad2014["raw_points"] == 50).all()),
                   str(list(ad2014["raw_points"]))))

    # 6. Стат-тест команды действительно измеряет эффект: наклон отрицательный
    checks.append(("наклон team_move < 0 (сильнее команда -> лучше финиш)",
                   R["b6_move"]["slope_positions_per_rank"] < 0,
                   round(R["b6_move"]["slope_positions_per_rank"], 3)))

    # 7. Возрастной пик современной эпохи определён внутри диапазона и правдоподобен
    peaks = R["b5"]["age_peaks"]
    modern = peaks[peaks["era"] == "2010–2026"].iloc[0]
    checks.append(("пик возраста 2010–2026 внутренний и в диапазоне 28–34",
                   bool(modern["peak_interior"]) and 28 <= modern[
                       "peak_age_finish_pct"] <= 34,
                   f"age={modern['peak_age_finish_pct']}, "
                   f"interior={modern['peak_interior']}"))

    all_ok = True
    print("\n=== САМОПРОВЕРКА (здравость результатов) ===")
    for name, ok, val in checks:
        status = "OK " if ok else "FAIL"
        if not ok:
            all_ok = False
        print(f"  [{status}] {name}: {val}")
    if not all_ok:
        raise AssertionError("Часть самопроверок провалена!")
    return all_ok


def main():
    print("=== F1-анализ: пайплайн с нуля ===")
    _fresh_output()

    print("[1/5] Извлечение и очистка данных...")
    df = extract.load_race_results()
    audit = extract.load_audit_counts()
    print(f"      строк после очистки: {len(df)} "
          f"(сырых RACE_RESULT: {audit['race_result_rows_raw']})")

    print("[2/5] Анализ 6 блоков...")
    R = {
        "b1": analyze.block1_evolution(df),
        "b2": analyze.block2_head_to_head(df),
        "b3": analyze.block3_cross_era(df),
        "b4": analyze.block4_qual_vs_race(df),
        "b5": analyze.block5_age_curve(df),
        "b6_home": analyze.block6_home_gp(df),
        "b6_move": analyze.block6_team_move(df),
    }

    print("[3/5] Сохранение метрик...")
    summary = _save_metrics(R, df, audit)

    print("[4/5] Генерация графиков (PNG)...")
    yearly, struct, ages = R["b1"]
    drv_grid = R["b4"]["driver_grid_finish"]
    annotate = list(R["b4"]["overtakers"]["name"].head(4)) + \
        list(R["b4"]["qualifiers"]["name"].head(4)) + \
        ["Lewis Hamilton", "Max Verstappen", "Ayrton Senna", "Jim Clark",
         "Juan Manuel Fangio", "Michael Schumacher"]
    charts = [
        viz.chart_calendar(yearly),
        viz.chart_dnf(yearly, struct),
        viz.chart_age_profiles(df),
        viz.chart_h2h_dumbbell(R["b2"]["h2h_top_raw"], df),
        viz.chart_h2h_rating(R["b2"]["h2h_per_driver"]),
        viz.chart_era_normalization(R["b3"]["era_comparison"]),
        viz.chart_pole_value(R["b4"]["pole_by_year"]),
        viz.chart_circuit_type(R["b4"]["pole_by_circuit_type"]),
        viz.chart_qual_vs_race(drv_grid, annotate),
        viz.chart_age_curve(R["b5"]["smooth_curves"]),
        viz.chart_home_gp(R["b6_home"]),
        viz.chart_team_move(R["b6_move"]),
    ]
    for c in charts:
        print(f"      {c.name}  ({c.stat().st_size // 1024} КБ)")

    print("[5/5] Сборка интерактивного дашборда...")
    dash = build_dashboard(R, df)
    print(f"      {dash.name}  ({dash.stat().st_size // 1024} КБ)")

    _self_checks(df, R, audit)

    print("\n=== Пайплайн завершён успешно ===")
    print(f"Метрики: {METRICS_DIR}")
    print(f"Графики: {CHARTS_DIR} ({len(charts)} PNG)")
    print(f"Дашборд: {dash}")


if __name__ == "__main__":
    main()