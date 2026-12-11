"""Статичные графики (PNG, 200 DPI) в output/charts/."""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd
import seaborn as sns

plt.rcParams.update({
    "figure.dpi": 100,
    "savefig.dpi": 200,
    "font.size": 10,
    "axes.titlesize": 12,
    "axes.labelsize": 10,
    "axes.grid": True,
    "grid.alpha": 0.3,
    "legend.frameon": False,
})
sns.set_style("whitegrid", {"grid.linewidth": 0.5})

CHART_DIR = Path("output/charts")
ANNOT = {"block1": "Данные: все Гран-при чемпионата мира 1950-2026, "
                    "Indianapolis 500 (1950-1960) исключён.",
         "block2": "Фильтр: совместные старты напарников в одном болиде "
                   "(constructor_id), >= 8 совместных гонок в сезоне; "
                   "делящиеся машины исключены.",
         "block3": "Фильтр: все старты 1950-2026 без Indianapolis 500; "
                   "рейтинги win-rate и team-share — при >= 200 стартах.",
         "block4": "Фильтр: все стартовавшие гонщики 1950-2026 без Indianapolis 500.",
         "block5": "Фильтр: старты гонщиков в возрасте 16-55 лет, очки приведены к "
                   "современной шкале (победитель = 25).",
         "block6": "Фильтр: все стартовавшие гонщики 1950-2026 без Indianapolis 500."}


def _save(fig, name: str):
    fig.tight_layout()
    fig.savefig(CHART_DIR / name, bbox_inches="tight")
    plt.close(fig)


def chart1_calendar_participants(yearly: pd.DataFrame):
    fig, ax1 = plt.subplots(figsize=(10, 4.5))
    ax1.plot(yearly["year"], yearly["races"], color="#1f77b4", lw=2,
             label="Гонок в сезоне")
    ax1.set_xlabel("Год")
    ax1.set_ylabel("Число гонок в сезоне", color="#1f77b4")
    ax1.tick_params(axis="y", labelcolor="#1f77b4")
    ax2 = ax1.twinx()
    ax2.plot(yearly["year"], yearly["entries"], color="#d62728", lw=1.5,
             label="Уникальных гонщиков-участников в сезоне")
    ax2.set_ylabel("Уникальных гонщиков в сезоне", color="#d62728")
    ax2.tick_params(axis="y", labelcolor="#d62728")
    ax2.grid(False)
    lines = ax1.get_lines() + ax2.get_lines()
    ax1.legend(lines, [l.get_label() for l in lines], loc="upper left")
    ax1.set_title("Календарь и участники Формулы-1 по годам, 1950-2026")
    fig.text(0.01, 0.01, ANNOT["block1"], fontsize=7, color="gray")
    _save(fig, "01_calendar_participants.png")


def chart2_dnf_evolution(yearly: pd.DataFrame):
    y = yearly.sort_values("year")
    fig, ax1 = plt.subplots(figsize=(10, 4.5))
    other = 1 - y["mechanical_share"] - y["accident_share"]
    ax1.stackplot(y["year"], y["mechanical_share"] * 100,
                  y["accident_share"] * 100, other.clip(lower=0) * 100,
                  labels=["Механические", "Аварии / ошибки пилотов", "Прочее"],
                  colors=["#4c72b0", "#dd8452", "#cfcfcf"], alpha=0.85)
    ax1.set_ylabel("Доля причин сходов среди всех DNF, %")
    ax1.set_ylim(0, 100)
    ax1.set_xlabel("Год")
    ax2 = ax1.twinx()
    ax2.plot(y["year"], y["dnf_rate"] * 100, color="black", lw=2,
             label="Доля DNF среди стартовавших, %")
    ax2.set_ylabel("DNF-рейт, %", color="black")
    ax2.grid(False)
    ax2.set_ylim(0, 70)
    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc="center left", bbox_to_anchor=(1.01, 0.5))
    ax1.set_title("Надежность болидов: DNF-рейт и структура причин сходов")
    fig.text(0.01, 0.01, ANNOT["block1"], fontsize=7, color="gray")
    _save(fig, "02_dnf_evolution.png")


def chart3_age_profile(yearly: pd.DataFrame):
    y = yearly.sort_values("year")
    fig, ax = plt.subplots(figsize=(10, 4.5))
    for col, color, label in [("avg_peloton_age", "#4c72b0", "Средний возраст пелотона"),
                              ("debut_avg_age", "#55a868", "Возраст дебюта (по годам дебюта)"),
                              ("winner_avg_age", "#c44e52", "Средний возраст победителей гонки")]:
        ax.plot(y["year"], y[col], lw=1.2, color=color, alpha=0.35)
        ax.plot(y["year"], y[col].rolling(3, center=True, min_periods=1).mean(),
                lw=2, color=color, label=label)
    ax.set_xlabel("Год")
    ax.set_ylabel("Возраст, лет")
    ax.legend(loc="lower left")
    ax.set_title("Возрастной профиль пелотона Ф1 (thin — год, thick — 3-летнее среднее)")
    fig.text(0.01, 0.01, ANNOT["block1"], fontsize=7, color="gray")
    _save(fig, "03_age_profile.png")


def chart4_h2h_dumbbell(ranked: pd.DataFrame):
    top = ranked.head(12).iloc[::-1]
    fig, ax = plt.subplots(figsize=(9, 6))
    y = np.arange(len(top))
    for i, (_, r) in enumerate(top.iterrows()):
        ax.plot([r["grid_edge"], r["finish_edge"]], [i, i], color="#bbb", lw=2)
    ax.scatter(top["grid_edge"], y, color="#4c72b0", zorder=3, label="Превосходство в квалификации (позиции)")
    ax.scatter(top["finish_edge"], y, color="#c44e52", zorder=3, label="Превосходство в гонке (позиции)")
    ax.set_yticks(y, top["driver"].str.title())
    ax.set_xlabel("Среднее превосходство над напарником, позиций (больше — лучше)")
    ax.set_xlim(-1, 10)
    ax.legend(loc="lower right")
    ax.set_title("Топ-12 по доминированию над напарниками (взвешенно по совместным гонкам)")
    fig.text(0.01, 0.01, ANNOT["block2"] + " Порог: >= 3 сезона и >= 60 совместных стартов.",
             fontsize=7, color="gray")
    _save(fig, "04_h2h_dumbbell.png")


def chart5_norm_rankings(rankings: pd.DataFrame):
    fig, axes = plt.subplots(1, 3, figsize=(13, 5.5))
    cols = list(rankings.columns)
    titles = ["Сырые карьерные очки", "Единая современная шкала очков",
              "Win-rate (>= 200 стартов)"]
    for ax, col, title in zip(axes, cols, titles):
        names = rankings[col].str.title().str.split().str[-1]
        for i in range(len(names)):
            ax.text(0, i, f"{i+1}. {names[i]}", ha="right", va="center", fontsize=9)
            ax.text(1, i, f"{i+1}", ha="left", va="center", fontsize=9)
        ax.set_xlim(-1.6, 1.3)
        ax.set_ylim(len(names) - 0.5, -0.5)
        ax.set_title(title, fontsize=10)
        ax.axis("off")
    fig.suptitle("Топ-15 гонщиков по трем способам нормализации эпох", y=1.0)
    fig.text(0.01, 0.01, ANNOT["block3"], fontsize=7, color="gray")
    _save(fig, "05_norm_rankings.png")


def chart6_pole_to_win(by_decade: pd.DataFrame):
    d = by_decade
    fig, ax = plt.subplots(figsize=(10, 4.5))
    x = d["decade"].astype(str) + "-е"
    ax.plot(x, d["pole_to_win_rate"], "o-", color="#4c72b0", lw=2,
            label="Победа с поула, % стартов с поула")
    ax.plot(x, d["front_row_to_win_rate"], "s-", color="#55a868", lw=2,
            label="Победа с первого ряда, %")
    ax.plot(x, d["front_row_to_podium_rate"], "^-", color="#c44e52", lw=2,
            label="Пьедестал с первого ряда, %")
    ax.plot(x, d["win_from_grid10plus_rate"] * 10, "d--", color="#8172b3", lw=1.5,
            label="Победа с 10-й позиции и глубже, % (x10)")
    for xi, yi in zip(x, d["pole_to_win_rate"]):
        ax.annotate(f"{yi:.0f}%", (xi, yi), textcoords="offset points",
                    xytext=(0, 7), ha="center", fontsize=8)
    ax.set_xlabel("Десятилетие")
    ax.set_ylabel("Вероятность, %")
    ax.legend(loc="center left", bbox_to_anchor=(1.01, 0.5))
    ax.set_title("Роль стартовой позиции в победе по десятилетиям")
    fig.text(0.01, 0.01, ANNOT["block4"], fontsize=7, color="gray")
    _save(fig, "06_pole_to_win.png")


def chart7_grid_vs_finish(b4: dict):
    drv = b4["drivers"]
    fig, ax = plt.subplots(figsize=(8.5, 7))
    sc = ax.scatter(drv["avg_grid"], drv["avg_finish"],
                    s=drv["starts"] * 0.8, alpha=0.55, color="#4c72b0",
                    edgecolors="white", linewidths=0.5)
    lim = [0, max(drv["avg_grid"].max(), drv["avg_finish"].max()) + 1]
    ax.plot(lim, lim, color="gray", lw=1, ls="--", label="y = x (квалификация = гонка)")
    edge = drv["race_over_quali_edge"]
    note = pd.concat([drv.assign(edge=edge).nlargest(4, "edge"),
                      drv.assign(edge=edge).nsmallest(4, "edge")])
    for _, r in note.iterrows():
        ax.annotate(r["full_name"].split()[-1], (r["avg_grid"], r["avg_finish"]),
                    textcoords="offset points", xytext=(6, 4), fontsize=8)
    ax.set_xlabel("Средняя стартовая позиция (все старты)")
    ax.set_ylabel("Средняя позиция финиша (классифицированные финишеры)")
    ax.set_xlim(lim)
    ax.set_ylim(lim[::-1])
    ax.legend(loc="upper left")
    ax.set_title("Квалификация против гонки: размер точки — число стартов (>= 100)")
    fig.text(0.01, 0.01, ANNOT["block4"] + " Под точкой диагонали гонщик в среднем "
             "лучше финиширует, чем его стартовая позиция.", fontsize=7, color="gray")
    _save(fig, "07_grid_vs_finish.png")


def chart8_age_curve(b5: dict):
    curve = b5["curve"]
    peaks = b5["peaks"].set_index("era")["peak_age"]
    fig, ax = plt.subplots(figsize=(10, 5))
    colors = {"1950-1979": "#4c72b0", "1980-2009": "#dd8452", "2010-2026": "#55a868"}
    for era, g in curve.groupby("era"):
        g = g[g["n"] >= 300].sort_values("age_bin")
        ax.plot(g["age_bin"], g["points_per_start"], "o-", ms=3, lw=1.5,
                color=colors[era], alpha=0.5)
        roll = g["points_per_start"].rolling(3, center=True, min_periods=2).mean()
        ax.plot(g["age_bin"], roll, lw=2.5, color=colors[era], label=era)
        pk = int(peaks[era])
        ax.axvline(pk, color=colors[era], ls="--", lw=1, alpha=0.7)
        ax.annotate(f"пик {pk}", (pk, roll.max()), textcoords="offset points",
                    xytext=(5, -12), fontsize=9, color=colors[era])
    ax.set_xlabel("Возраст гонщика в гонке, лет")
    ax.set_ylabel("Очки за старт (современная шкала)")
    ax.legend(title="Эпоха", loc="upper right")
    ax.set_title("Возрастная кривая результативности по эпохам")
    fig.text(0.01, 0.01, ANNOT["block5"] + " Тонкая линия — годичные бины, "
             "жирная — 3-точечное среднее; Age bins with n < 300 скрыты.",
             fontsize=7, color="gray")
    _save(fig, "08_age_curve.png")


def chart9_home_effect(b6: dict):
    t = b6["home_effect_table"]
    fig, ax = plt.subplots(figsize=(8, 4.5))
    x = np.arange(len(t))
    w = 0.35
    home = t["home"] * 100
    away = t["away"] * 100
    ci_low = np.array([c[0] for c in t["ci95_pp"]])
    ci_high = np.array([c[1] for c in t["ci95_pp"]])
    err_lo = np.clip(-ci_low, 0, None)
    err_hi = np.clip(ci_high, 0, None)
    ax.bar(x - w / 2, home, w, color="#4c72b0", label="Домашний Гран-при")
    ax.bar(x + w / 2, away, w, color="#cfcfcf", label="Прочие Гран-при",
           edgecolor="gray")
    ax.errorbar(x + w / 2, away, yerr=[err_lo, err_hi], fmt="none",
                ecolor="black", capsize=4, label="95% ДИ разницы home-away")
    for xi, v in zip(x - w / 2, home):
        ax.annotate(f"{v:.1f}%", (xi, v), textcoords="offset points",
                    xytext=(0, 4), ha="center", fontsize=9)
    for xi, v in zip(x + w / 2, away):
        ax.annotate(f"{v:.1f}%", (xi, v), textcoords="offset points",
                    xytext=(0, 4), ha="center", fontsize=9)
    for xi, row in zip(x, t.itertuples()):
        sig = "p<0.01 **" if row.p_value < 0.01 else ("p<0.05 *" if row.p_value < 0.05 else "n.s.")
        ax.annotate(f"{sig}", (xi, max(home[xi], away[xi]) + 1.6), ha="center",
                    fontsize=9)
    ax.set_xticks(x, ["Podium rate", "Win rate"])
    ax.set_ylabel("% стартов")
    ax.set_ylim(0, max(home.max(), away.max()) * 1.35)
    ax.legend(loc="upper right")
    ax.set_title("Гипотеза 1: эффект домашнего Гран-при (z-тест долей)")
    ex = b6["home_effect_extra"]
    fig.text(0.01, 0.01, f"Home starts: {ex['n_home_starts']}, away starts: "
             f"{ex['n_away_starts']}. " + ANNOT["block6"], fontsize=7, color="gray")
    _save(fig, "09_home_gp_effect.png")


def chart10_fastest_lap(b6: dict):
    t = b6["fl_by_bucket"].copy()
    order = ["<2014 (контекст)", "2014-2018 (без бонуса)",
             "2019-2022 (бонус за FL)", "2023+ (бонус отменен)"]
    t["bucket"] = pd.Categorical(t["bucket"], order, ordered=True)
    t = t.sort_values("bucket")
    fig, ax = plt.subplots(figsize=(9, 4.5))
    bars = ax.bar(range(len(t)), t["fl_rate"], color=["#cfcfcf", "#4c72b0",
                                                      "#c44e52", "#4c72b0"],
                  width=0.6)
    for i, (_, r) in enumerate(t.iterrows()):
        ax.annotate(f"{r['fl_rate']}%\n(n={r['races']})", (i, r["fl_rate"]),
                    textcoords="offset points", xytext=(0, 4), ha="center",
                    fontsize=9)
    ax.set_xticks(range(len(t)), t["bucket"].astype(str), rotation=12)
    ax.set_ylabel("% гонок, в которых зафиксирован быстрый круг")
    ax.set_ylim(90, 101)
    test = b6["fl_test"]
    ax.set_title(f"Гипотеза 2: бонусное очко за быстрый круг и частота FL "
                 f"(z={test['z']:.2f}, p={test['p_value']:.2f})")
    fig.text(0.01, 0.01, ANNOT["block6"] + " Гипотеза не подтверждается: частота "
             "быстрого круга почти не зависит от наличия бонусного очка.",
             fontsize=7, color="gray")
    _save(fig, "10_fastest_lap_bonus.png")


def chart11_heatmap(b4: dict):
    hm = b4["heatmap_type_era"]
    order_type = ["STREET", "ROAD", "RACE"]
    hm = hm.set_index("circuit_type").reindex(order_type)
    fig, ax = plt.subplots(figsize=(7, 4))
    sns.heatmap(hm, annot=True, fmt=".1f", cmap="RdYlGn", ax=ax,
                cbar_kws={"label": "P(победа с поула), %"})
    labels = {"STREET": "Городские", "ROAD": "Парковые/полугородские",
              "RACE": "Стационарные автодромы"}
    ax.set_yticks(range(len(hm.index)), [labels[i] for i in hm.index])
    ax.set_xlabel("Эпоха")
    ax.set_ylabel("Тип трассы")
    ax.set_title("Вероятность победы с поула: тип трассы x эпоха, %")
    fig.text(0.01, 0.01, ANNOT["block4"], fontsize=7, color="gray")
    _save(fig, "11_pole_to_win_heatmap.png")


def make_all_charts(b1, b2, b3, b4, b5, b6):
    CHART_DIR.mkdir(parents=True, exist_ok=True)
    chart1_calendar_participants(b1["yearly"])
    chart2_dnf_evolution(b1["yearly"])
    chart3_age_profile(b1["yearly"])
    chart4_h2h_dumbbell(b2["ranked"])
    chart5_norm_rankings(b3["rankings_top15"])
    chart6_pole_to_win(b4["by_decade"])
    chart7_grid_vs_finish(b4)
    chart8_age_curve(b5)
    chart9_home_effect(b6)
    chart10_fastest_lap(b6)
    chart11_heatmap(b4)