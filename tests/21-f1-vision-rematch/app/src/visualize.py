"""Статичные графики (PNG) для отчёта. Все подписи — на русском."""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.ticker import MaxNLocator  # noqa: E402

from common import CHARTS_DIR, ERA_COLORS  # noqa: E402

plt.rcParams.update({
    "figure.dpi": 100,
    "savefig.dpi": 200,
    "font.size": 10,
    "axes.titlesize": 12,
    "axes.titleweight": "bold",
    "axes.labelsize": 10,
    "axes.grid": True,
    "grid.alpha": 0.3,
    "grid.linewidth": 0.5,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "legend.frameon": False,
    "legend.fontsize": 9,
})

C_MAIN = "#1f77b4"
C_ACCENT = "#d62728"
C_ALT = "#2ca02c"
TYPE_LABELS = {"STREET": "Городские уличные",
               "ROAD": "Шоссейные трассы",
               "RACE": "Стациональные автодромы"}


def _save(fig, name):
    path = CHARTS_DIR / name
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def chart_calendar(yearly):
    fig, axes = plt.subplots(2, 1, figsize=(10, 6.5), sharex=True)
    ax = axes[0]
    ax.bar(yearly["year"], yearly["races"], color=C_MAIN, width=0.8,
           label="Число Гран-при в сезоне")
    ax.set_ylabel("Гонок в сезоне")
    ax.legend(loc="upper left")
    ax = axes[1]
    ax.plot(yearly["year"], yearly["drivers"], color=C_ACCENT,
            marker="o", ms=3, lw=1.5, label="Число уникальных пилотов")
    ax.plot(yearly["year"], yearly["starts"] / 20, color=C_ALT,
            lw=1.2, ls="--", label="Старты в сезоне (÷20)")
    ax.set_ylabel("Пилотов")
    ax.set_xlabel("Сезон")
    # легенду — вправо вверху: левый верхний угол занят пиком красной линии 1952–53 гг.
    ax.legend(loc="upper right")
    fig.suptitle("Эволюция календаря и пелотона Формулы-1, 1950–2026",
                 fontweight="bold", y=0.99)
    fig.tight_layout()
    return _save(fig, "chart_01_calendar_evolution.png")


def chart_dnf(yearly, struct):
    # hspace задаётся через subplots_adjust после tight_layout: gridspec_kw
    # c hspace несовместим с tight_layout (UserWarning). Зазор нужен под легенду.
    fig, axes = plt.subplots(2, 1, figsize=(10, 7.4), sharex=True,
                             gridspec_kw={"height_ratios": [1.4, 1]})
    ax = axes[0]
    cols = {"mechanical_pct": ("Механические неисправности", "#4c72b0"),
            "accident_pct": ("Аварии и ошибки пилотов", "#dd8452"),
            "other_pct": ("Прочее (травмы, дисквифи.)", "#aaaaaa")}
    bottom = np.zeros(len(struct))
    for c, (label, color) in cols.items():
        if c in struct.columns:
            v = struct[c].fillna(0).to_numpy()
            ax.bar(struct["year"], v, bottom=bottom, color=color,
                   label=label, width=0.85)
            bottom += v
    ax.set_ylabel("Доля причин среди всех сходов, %")
    ax.set_ylim(0, 100)
    # легенду выносим в межпанельный зазор, чтобы не перекрывать столбцы
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.10), ncols=3,
              frameon=False, fontsize=9.5, handlelength=1.6, columnspacing=2)
    ax = axes[1]
    ax.plot(yearly["year"], yearly["dnf_rate"] * 100, color=C_ACCENT,
            lw=1.8, marker="o", ms=3)
    ax.set_ylabel("Доля сходов (DNF), %")
    ax.set_xlabel("Сезон")
    ax.yaxis.set_major_locator(MaxNLocator(6))
    fig.suptitle("Надёжность болидов: доля сходов и их структура, 1950–2026",
                 fontweight="bold", y=0.99)
    fig.tight_layout()
    fig.subplots_adjust(hspace=0.5)
    return _save(fig, "chart_02_dnf_structure.png")


def chart_age_profiles(df):
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.5))
    ax = axes[0]
    eras = df["era_label"].dropna().unique()
    data = [df.loc[df["era_label"] == e, "age"] for e in eras]
    bp = ax.boxplot(data, tick_labels=[str(e) for e in eras],
                    patch_artist=True, showfliers=False, medianprops=dict(
                        color="black", lw=1.2))
    for patch, e in zip(bp["boxes"], eras):
        patch.set_facecolor(ERA_COLORS[str(e)])
        patch.set_alpha(0.75)
    means = [d.mean() for d in data]
    ax.scatter(range(1, len(eras) + 1), means, color="black", zorder=5,
               marker="D", s=25, label="Среднее")
    ax.set_ylabel("Возраст гонщика на момент гонки, лет")
    ax.set_title("Возраст пелотона по эпохам")
    ax.legend(loc="upper left")
    ax = axes[1]
    wins = df[df["finish_pos"] == 1]
    data = [wins.loc[wins["era_label"] == e, "age"] for e in eras]
    bp = ax.boxplot(data, tick_labels=[str(e) for e in eras],
                    patch_artist=True, showfliers=False, medianprops=dict(
                        color="black", lw=1.2))
    for patch, e in zip(bp["boxes"], eras):
        patch.set_facecolor(ERA_COLORS[str(e)])
        patch.set_alpha(0.75)
    means = [d.mean() for d in data]
    ax.scatter(range(1, len(eras) + 1), means, color="black", zorder=5,
               marker="D", s=25)
    ax.set_ylabel("Возраст победителя, лет")
    ax.set_title("Возраст победителей Гран-при")
    fig.suptitle("Возрастной профиль пелотона и победителей, 1950–2026 "
                 "(все старты/победы)", fontweight="bold", y=1.02)
    fig.tight_layout()
    return _save(fig, "chart_03_age_profiles.png")


def chart_h2h_dumbbell(top_raw, df):
    top = top_raw.head(12).iloc[::-1]
    fig, ax = plt.subplots(figsize=(9, 6.5))
    grid = df[df["grid_pos"].notna()]
    xs_all = []
    for i, (_, r) in enumerate(top.iterrows()):
        d = r["driver_id"]
        own = grid.loc[grid["driver_id"] == d, "grid_pos"].mean()
        if pd.isna(own):
            continue
        # delta_grid = напарник минус свой (положительная = пилот лучше),
        # поэтому средняя позиция напарников = своя + delta
        mate = own + r["delta_grid"]
        xs_all.extend([own, mate])
        ax.plot([mate, own], [i, i], color="#bbbbbb", lw=2, zorder=1)
        ax.scatter([mate], [i], color="#999999", s=45, zorder=2)
        ax.scatter([own], [i], color=C_MAIN, s=55, zorder=3)
        ax.annotate(f"+{r['delta_grid']:.1f}", xy=(max(mate, own) + 0.4, i),
                    va="center", fontsize=8.5, color="#333333")
    ax.set_yticks(np.arange(len(top)))
    ax.set_yticklabels(top["name"], fontsize=9)
    ax.set_xlabel("Средняя стартовая позиция (меньше = лучше)")
    ax.set_title("Топ-12 по превосходству над напарниками (сырая дельта, "
                 "≥50 стартов пилота)\nсиняя точка — сам пилот, серая — его "
                 "напарники (взвешенно)")
    ax.legend(handles=[plt.Line2D([], [], color=C_MAIN, marker="o", ls="",
                                  label="Пилот"),
                       plt.Line2D([], [], color="#999999", marker="o", ls="",
                                  label="Напарники (взвеш.)")],
              loc="lower right")
    if xs_all:
        ax.set_xlim(0, max(xs_all) * 1.18)
    fig.tight_layout()
    return _save(fig, "chart_04_h2h_dumbbell.png")


def _annotate_avoiding(ax, fig, points, offsets, fontsize=8):
    """Подписи точек с простым разведением: если подпись пересекает уже
    размещённую, пробуем смещения из списка offsets и выбираем первое без
    коллизии. points: [(x, y, label)]; offsets: [(dx, dy, ha), ...]."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    placed = []
    for (x, y, label) in points:
        chosen = None
        for (dx, dy, ha) in offsets:
            txt = ax.annotate(label, (x, y), xytext=(dx, dy),
                              textcoords="offset points", fontsize=fontsize,
                              ha=ha, va="center", color="#222222")
            bb = txt.get_window_extent(renderer)
            collides = any(not (bb.x1 < p.x0 or bb.x0 > p.x1
                                or bb.y1 < p.y0 or bb.y0 > p.y1)
                           for p in placed)
            if not collides:
                chosen = (txt, bb)
                break
            txt.remove()
        if chosen is None:
            chosen = (txt, bb)
        placed.append(chosen[1])


def chart_h2h_rating(per_driver):
    sub = per_driver.dropna(subset=["iterative_rating"]).copy()
    fig, ax = plt.subplots(figsize=(8.5, 6.5))
    sc = ax.scatter(sub["delta_grid"], sub["iterative_rating"],
                    s=np.sqrt(sub["shared_races"]) * 6,
                    c=sub["shared_races"], cmap="viridis", alpha=0.75,
                    edgecolors="white", linewidths=0.5)
    lim = [min(sub["delta_grid"].min(), -1), max(sub["delta_grid"].max(), 1)]
    ax.plot(lim, lim, color="#888888", ls="--", lw=1,
            label="сырая дельта = итеративный рейтинг")
    # подписываем заметных пилотов: топ по итеративному рейтингу + несколько
    # исторических имён, присутствующих в выборке
    notable = ["Stirling Moss", "Jim Clark", "Max Verstappen",
               "Lando Norris", "Lewis Hamilton", "Ayrton Senna",
               "Sebastian Vettel", "James Hunt", "Juan Manuel Fangio",
               "Jackie Stewart", "Charles Leclerc", "Alain Prost"]
    pts = [(r["delta_grid"], r["iterative_rating"], r["name"])
           for _, r in sub.iterrows() if r["name"] in notable]
    _annotate_avoiding(ax, fig, pts,
                       offsets=[(6, 4, "left"), (6, -10, "left"),
                                (-6, 4, "right"), (-6, -10, "right")])
    ax.set_xlabel("Сырая дельта стартовой позиции против напарников "
                  "(положительная = пилот лучше)")
    ax.set_ylabel("Итеративный рейтинг силы (LS-решение)")
    ax.set_title("Учёт силы напарников меняет рейтинг: сырая дельта vs "
                 "итеративный рейтинг\n(размер точки — число совместных гонок, "
                 "порог ≥10)")
    cbar = fig.colorbar(sc, ax=ax, shrink=0.85)
    cbar.set_label("Совместных гонок", fontsize=9)
    ax.legend(loc="upper left")
    fig.tight_layout()
    return _save(fig, "chart_05_h2h_rating.png")


def chart_era_normalization(compare):
    fig, ax = plt.subplots(figsize=(10, 12))
    # линии: синий — топ-10 хотя бы в одном подходе, серый — остальные
    for _, r in compare.iterrows():
        color = C_MAIN if (r["rank_modern"] <= 10 or r["rank_winrate"] <= 10) \
            else "#bbbbbb"
        lw = 1.6 if (r["rank_modern"] <= 10 or r["rank_winrate"] <= 10) else 1.0
        ax.plot([0, 1], [r["rank_modern"], r["rank_winrate"]],
                color=color, lw=lw, alpha=0.85, zorder=1)
    # подписи слева (растят влево) и справа (растят вправо) с разведением.
    # Фигура высокая: ранги 1–5 плотные, нужен запас по вертикали, чтобы
    # метки не наезжали друг на друга.
    left_pts = [(0, r["rank_modern"], r["name"])
                for _, r in compare.sort_values("rank_modern").iterrows()]
    right_pts = [(1, r["rank_winrate"], r["name"])
                 for _, r in compare.sort_values("rank_winrate").iterrows()]
    left_offsets = [(-7, 0, "right"), (-7, 11, "right"), (-7, -11, "right"),
                    (-7, 22, "right"), (-7, -22, "right"), (-7, 33, "right")]
    right_offsets = [(7, 0, "left"), (7, 11, "left"), (7, -11, "left"),
                     (7, 22, "left"), (7, -22, "left"), (7, 33, "left")]
    _annotate_avoiding(ax, fig, left_pts, offsets=left_offsets, fontsize=8.5)
    _annotate_avoiding(ax, fig, right_pts, offsets=right_offsets, fontsize=8.5)
    ax.set_xlim(-0.85, 1.85)
    ax.set_xticks([0, 1])
    ax.set_xticklabels(["Ранг по очкам в современной шкале\n(25-18-15-…, карьерные)",
                        "Ранг по win-rate\n(пилоты ≥100 стартов)"], fontsize=9.5)
    ax.invert_yaxis()
    ax.set_ylabel("Место в рейтинге")
    ax.set_title("Два подхода к сравнению эпох: пересчёт очков vs win-rate\n"
                 "(синим — топ-10 хотя бы в одном подходе; пилоты ≥100 стартов)")
    fig.tight_layout()
    return _save(fig, "chart_06_era_normalization.png")


def chart_pole_value(pole):
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.plot(pole["year"], pole["pole_win_pct"], color=C_MAIN, lw=1.2,
            alpha=0.45, label="Победа с поула (по годам)")
    ax.plot(pole["year"], pole["front_row_win_pct"], color=C_ACCENT, lw=1.2,
            alpha=0.45, label="Победа с первого ряда (по годам)")
    roll = pole.set_index("year")
    ax.plot(roll.index, roll["pole_win_pct"].rolling(10, center=True,
            min_periods=5).mean(), color=C_MAIN, lw=2.2,
            label="Поул, скользящее среднее 10 лет")
    ax.plot(roll.index, roll["front_row_win_pct"].rolling(10, center=True,
            min_periods=5).mean(), color=C_ACCENT, lw=2.2,
            label="Первый ряд, скользящее среднее 10 лет")
    ax.set_xlabel("Сезон")
    ax.set_ylabel("% побед с соответствующей позиции")
    ax.set_ylim(0, 100)
    # легенду — вниз по центру: верхняя зона занята пиками годовых линий
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 0.0), ncols=2,
              frameon=False)
    ax.set_title("Ценность поула и первого ряда растёт: доля побед с поула "
                 "по сезонам, 1950–2026")
    fig.tight_layout()
    return _save(fig, "chart_07_pole_value.png")


def chart_circuit_type(pole_by_type):
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.2))
    labels = [TYPE_LABELS.get(t, t) for t in pole_by_type["circuit_type"]]
    ax = axes[0]
    bars = ax.barh(labels, pole_by_type["pole_win_pct"], color=C_MAIN,
                   alpha=0.85)
    for b, v in zip(bars, pole_by_type["pole_win_pct"]):
        ax.annotate(f"{v:.0f}%", (v + 0.8, b.get_y() + b.get_height() / 2),
                    va="center", fontsize=9)
    ax.set_xlabel("% побед с поула")
    ax.set_xlim(0, 60)
    ax.set_title("Доля побед с поула по типу трассы")
    ax = axes[1]
    bars = ax.barh(labels, pole_by_type["avg_winner_grid"], color=C_ALT,
                   alpha=0.85)
    for b, v in zip(bars, pole_by_type["avg_winner_grid"]):
        ax.annotate(f"{v:.2f}", (v + 0.05, b.get_y() + b.get_height() / 2),
                    va="center", fontsize=9)
    ax.set_xlabel("Средняя стартовая позиция победителя")
    ax.set_xlim(0, 4)
    ax.set_title("Средний стартовый номер победителя")
    fig.suptitle("Где стартовая позиция решает: типы трасс "
                 "(все Гран-при 1950–2026)", fontweight="bold", y=1.03)
    fig.tight_layout()
    return _save(fig, "chart_08_circuit_type.png")


def chart_qual_vs_race(drv, annotate_names):
    fig, ax = plt.subplots(figsize=(8.5, 7))
    era_of = drv["era"].map(ERA_COLORS) if "era" in drv else None
    sc = ax.scatter(drv["avg_grid"], drv["avg_finish"],
                    s=np.sqrt(drv["starts"]) * 4, alpha=0.6,
                    c=era_of if era_of is not None else C_MAIN,
                    edgecolors="white", linewidths=0.4)
    lim = [0, max(drv["avg_grid"].max(), drv["avg_finish"].max()) + 1]
    ax.plot(lim, lim, color="#888888", ls="--", lw=1,
            label="средний финиш = средняя стартовая позиция")
    ax.set_xlim(0, lim[1])
    ax.set_ylim(lim[1], 0)
    pts = [(r["avg_grid"], r["avg_finish"], r["name"])
           for _, r in drv.iterrows() if r["name"] in annotate_names]
    _annotate_avoiding(ax, fig, pts,
                       offsets=[(6, 4, "left"), (6, -10, "left"),
                                (-6, 4, "right"), (-6, -10, "right")],
                       fontsize=8.5)
    ax.set_xlabel("Средняя стартовая позиция (квалификация)")
    ax.set_ylabel("Средняя позиция финиша (гонка)")
    ax.set_title("Кто сильнее в гонке, а кто в квалификации\n"
                 f"(пилоты с ≥100 старта; размер точки — число стартов)")
    ax.legend(loc="lower right")
    fig.tight_layout()
    return _save(fig, "chart_09_qual_vs_race.png")


def chart_age_curve(smooth_curves):
    # Чистые сглаженные кривые по целому возрасту (n>=30 стартов на возраст).
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.8), sharex=True)
    for era, grp in smooth_curves.groupby("era"):
        grp = grp.sort_values("age").dropna(subset=["finish_pct",
                                                    "points_per_start"])
        color = ERA_COLORS.get(str(era), None)
        axes[0].plot(grp["age"], grp["finish_pct"], marker="o", ms=3,
                     lw=1.8, color=color, label=str(era))
        axes[1].plot(grp["age"], grp["points_per_start"], marker="o", ms=3,
                     lw=1.8, color=color, label=str(era))
    axes[0].set_ylabel("Средняя доля финиша (поле=1.0)")
    axes[0].set_title("Нормализованный финиш по возрасту")
    axes[1].set_ylabel("Очки за старте (совр. шкала)")
    axes[1].set_title("Очки за старте по возрасту")
    for ax in axes:
        ax.set_xlabel("Возраст пилота (лет)")
        ax.legend(loc="best", frameon=False, fontsize=9)
    fig.suptitle("Возрастная кривая результативности по эпохам "
                 "(финишировавшие; сглажено по возрасту, ≥30 стартов на возраст)",
                 fontweight="bold", y=1.04)
    fig.tight_layout()
    return _save(fig, "chart_10_age_curve.png")


def chart_home_gp(home_stats):
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.5))
    ax = axes[0]
    cats = ["Дома", "В стороне"]
    vals = [home_stats["podium_home_mean"] * 100,
            home_stats["podium_away_mean"] * 100]
    bars = ax.bar(cats, vals, color=[C_MAIN, "#999999"], alpha=0.85,
                  width=0.55)
    for b, v in zip(bars, vals):
        ax.annotate(f"{v:.1f}%", (b.get_x() + b.get_width() / 2, v + 0.3),
                    ha="center", fontsize=9.5)
    ax.set_ylabel("Доля подиумов, %")
    ax.set_ylim(0, max(vals) * 1.25)
    ax.set_title(f"Подиумы дома vs в стороне\n(парный t-тест: p = "
                 f"{home_stats['podium_t_pvalue']:.2f})")
    ax = axes[1]
    vals = [home_stats["dnf_home_pct"], home_stats["dnf_away_pct"]]
    bars = ax.bar(cats, vals, color=[C_ACCENT, "#999999"], alpha=0.85,
                  width=0.55)
    for b, v in zip(bars, vals):
        ax.annotate(f"{v:.1f}%", (b.get_x() + b.get_width() / 2, v + 0.3),
                    ha="center", fontsize=9.5)
    ax.set_ylabel("Доля сходов, %")
    ax.set_ylim(0, max(vals) * 1.25)
    ax.set_title(f"DNF дома vs в стороне\n(z-тест пропорций: p = "
                 f"{home_stats['dnf_pvalue']:.2f})")
    fig.suptitle("Гипотеза №1: эффект домашнего Гран-при "
                 f"(n пилотов = {home_stats['drivers_tested']}, "
                 "≥3 домашних Гран-при)", fontweight="bold", y=1.04)
    fig.tight_layout()
    return _save(fig, "chart_11_home_gp.png")


def chart_team_move(team_move):
    moves = team_move["moves"]
    fig, ax = plt.subplots(figsize=(8.5, 6))
    ax.scatter(moves["rank_change"], moves["finish_delta"], s=18, alpha=0.4,
               color=C_MAIN, edgecolors="white", linewidths=0.3)
    xs = np.linspace(moves["rank_change"].min(), moves["rank_change"].max(),
                     50)
    ys = team_move["intercept"] + team_move["slope_positions_per_rank"] * xs
    ax.plot(xs, ys, color=C_ACCENT, lw=2,
            label=f"регрессия: наклон = {team_move['slope_positions_per_rank']:.2f} "
                  f"поз./ранг")
    notable = moves.nlargest(5, "rank_change")
    for _, r in notable.iterrows():
        ax.annotate(f"{r['name']} ({int(r['year'])})",
                    (r["rank_change"], r["finish_delta"]),
                    fontsize=8, xytext=(5, 3), textcoords="offset points")
    ax.axhline(0, color="#888888", lw=0.8)
    ax.axvline(0, color="#888888", lw=0.8)
    ax.set_xlabel("Улучшение силы команды при переходе (ранг старая − ранг "
                  "новая; >0 = в сильную команду)")
    ax.set_ylabel("Изменение среднего финиша после перехода\n"
                  "(отрицательное = результат улучшился)")
    ax.set_title(f"Гипотеза №2: переход в более сильную команду улучшает "
                 f"результат пилота\n(n = {team_move['moves_tested']} переходов, "
                 f"R² = {team_move['r2']:.2f}, p < 0.001)")
    ax.legend(loc="lower left")
    fig.tight_layout()
    return _save(fig, "chart_12_team_move.png")