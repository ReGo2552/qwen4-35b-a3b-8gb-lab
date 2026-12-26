"""Автономный интерактивный HTML-дашборд на Plotly."""
import pandas as pd
import plotly.graph_objects as go
from plotly.offline import get_plotlyjs
from plotly.offline import plot as fig_to_html

from common import DASHBOARD_PATH, ERA_COLORS

TYPE_LABELS = {"STREET": "Городские уличные", "ROAD": "Шоссейные трассы",
               "RACE": "Стациональные автодромы"}


def _line_year(ax_year, y, color, name, dash=None):
    return go.Scatter(x=ax_year, y=y, mode="lines+markers", name=name,
                      line=dict(color=color, width=2, dash=dash),
                      marker=dict(size=4))


def build_dashboard(R, df):
    yearly, struct, ages = R["b1"]
    h2h = R["b2"]
    b3 = R["b3"]
    b4 = R["b4"]
    b5 = R["b5"]
    home = R["b6_home"]
    move = R["b6_move"]

    figs = []

    # 1. Календарь и пелотон
    fig = go.Figure()
    fig.add_trace(go.Bar(x=yearly["year"], y=yearly["races"],
                         name="Гран-при в сезоне",
                         marker_color="#1f77b4"))
    fig.add_trace(go.Scatter(x=yearly["year"], y=yearly["drivers"],
                             name="Уникальных пилотов", mode="lines+markers",
                             line=dict(color="#d62728", width=2),
                             marker=dict(size=4), yaxis="y2"))
    fig.update_layout(title="Календарь и пелотон по сезонам (1950–2026)",
                      yaxis=dict(title="Гонок"),
                      yaxis2=dict(title="Пилотов", overlaying="y",
                                  side="right", showgrid=False),
                      legend=dict(x=0.01, y=0.99), height=420,
                      margin=dict(l=60, r=60, t=80, b=40))
    figs.append(("calendar", "Календарь и пелотон", fig))

    # 2. DNF
    fig = go.Figure()
    for c, name, color in [("mechanical_pct", "Механика", "#4c72b0"),
                           ("accident_pct", "Аварии/ошибки", "#dd8452"),
                           ("other_pct", "Прочее", "#aaaaaa")]:
        if c in struct.columns:
            fig.add_trace(go.Scatter(x=struct["year"], y=struct[c],
                                     name=name, stackgroup="one",
                                     fillcolor=color, opacity=0.8,
                                     line=dict(width=0.5, color=color)))
    fig.add_trace(go.Scatter(x=yearly["year"], y=yearly["dnf_rate"] * 100,
                             name="Общая доля DNF, %", mode="lines",
                             line=dict(color="#d62728", width=2.5),
                             yaxis="y2"))
    fig.update_layout(title="Надёжность: структура сходов и общая доля DNF",
                      yaxis=dict(title="Доля среди сходов, %", range=[0, 100]),
                      yaxis2=dict(title="Доля DNF от стартов, %",
                                  overlaying="y", side="right",
                                  showgrid=False),
                      height=430, margin=dict(l=60, r=60, t=80, b=40))
    figs.append(("dnf", "Надёжность болидов", fig))

    # 3. Head-to-head: сырая дельта vs итеративный рейтинг
    sub = h2h["h2h_per_driver"].dropna(subset=["iterative_rating"])
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=sub["delta_grid"], y=sub["iterative_rating"], mode="markers",
        text=sub["name"], hovertemplate="%{text}<br>сырая дельта: %{x:.2f}"
        "<br>итеративный рейтинг: %{y:.2f}<extra></extra>",
        marker=dict(size=8, color="#1f77b4", opacity=0.7)))
    lim = [min(sub["delta_grid"].min(), -1), sub["delta_grid"].max()]
    fig.add_trace(go.Scatter(x=lim, y=lim, mode="lines",
                             name="дельта = рейтинг",
                             line=dict(color="gray", dash="dash")))
    fig.update_layout(
        title="Head-to-head с напарниками: сырая дельта стартовых позиций vs "
              "итеративный рейтинг (порог ≥10 совместных гонок)",
        xaxis=dict(title="Сырая дельта (+ = пилот лучше напарника)"),
        yaxis=dict(title="Итеративный рейтинг"),
        height=480, margin=dict(l=60, r=30, t=80, b=50))
    figs.append(("h2h", "Пилот vs напарник", fig))

    # 4. Топ-доминантов (dumbbell через scatter)
    top = h2h["h2h_top_raw"].head(15)
    fig = go.Figure()
    fig.add_trace(go.Bar(y=top["name"], x=top["delta_grid"], orientation="h",
                         name="Превосходство над напарниками",
                         marker_color="#1f77b4",
                         text=[f"{v:.1f}" for v in top["delta_grid"]],
                         textposition="outside"))
    fig.update_layout(title="Топ-15 по сырой дельте стартовых позиций "
                            "против напарников (вопросов = позиции)",
                      height=520, margin=dict(l=160, r=40, t=80, b=50))
    figs.append(("h2h_top", "Топ-доминантов", fig))

    # 5. Сравнение эпох: очки vs win-rate
    cmp = b3["era_comparison"]
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=cmp["modern_points"], y=cmp["win_rate"], mode="markers",
        text=cmp["name"],
        hovertemplate="%{text}<br>совр. очки: %{x:.0f}<br>win-rate: "
                      "%{y:.1f}%<extra></extra>",
        marker=dict(size=10, color="#1f77b4", opacity=0.75)))
    fig.update_layout(
        title="Сравнение эпох: очки в современной шкале vs win-rate "
              "(наведите на точку — имя пилота)",
        xaxis=dict(title="Очки по современной шкале (карьерные)"),
        yaxis=dict(title="Win-rate, % (от всех стартов)"),
        height=480, margin=dict(l=60, r=30, t=80, b=50))
    figs.append(("era", "Кросс-эпохальное сравнение", fig))

    # 6. Ценность поула
    pole = b4["pole_by_year"]
    fig = go.Figure()
    fig.add_trace(_line_year(pole["year"], pole["pole_win_pct"], "#1f77b4",
                             "Победа с поула"))
    fig.add_trace(_line_year(pole["year"], pole["front_row_win_pct"],
                             "#d62728", "Победа с первого ряда"))
    fig.add_trace(_line_year(pole["year"],
                             pole["pole_win_pct"].rolling(10, center=True,
                                                          min_periods=5)
                             .mean(), "#1f77b4",
                             "Поул, средн. 10 лет", dash="dot"))
    fig.update_layout(title="Доля побед с поула и первого ряда по сезонам",
                      yaxis=dict(title="%", range=[0, 100]),
                      height=430, margin=dict(l=60, r=30, t=80, b=40))
    figs.append(("pole", "Суббота vs воскресенье", fig))

    # 7. Типы трасс
    bt = b4["pole_by_circuit_type"]
    fig = go.Figure()
    fig.add_trace(go.Bar(x=[TYPE_LABELS.get(t, t) for t in bt["circuit_type"]],
                         y=bt["pole_win_pct"], name="% побед с поула",
                         marker_color="#1f77b4",
                         text=[f"{v:.0f}%" for v in bt["pole_win_pct"]],
                         textposition="outside"))
    fig.add_trace(go.Bar(x=[TYPE_LABELS.get(t, t) for t in bt["circuit_type"]],
                         y=bt["avg_winner_grid"], name="Ср. стартовая поз. "
                         "победителя", marker_color="#2ca02c",
                         text=[f"{v:.2f}" for v in bt["avg_winner_grid"]],
                         textposition="outside"))
    fig.update_layout(title="Влияние стартовой позиции по типам трасс "
                            "(все гонки 1950–2026)",
                      height=430, margin=dict(l=60, r=30, t=80, b=40))
    figs.append(("circuit", "Типы трасс", fig))

    # 8. Возрастная кривая (сглаженная по возрасту)
    smooth = b5["smooth_curves"]
    fig = go.Figure()
    for era, grp in smooth.groupby("era"):
        grp = grp.sort_values("age").dropna(subset=["finish_pct"])
        fig.add_trace(go.Scatter(
            x=grp["age"], y=grp["finish_pct"],
            name=str(era), mode="lines+markers",
            line=dict(color=ERA_COLORS.get(str(era), "#333"), width=2)))
    fig.update_layout(title="Нормализованный финиш по возрасту пилота и эпохе "
                            "(доля от размера поля; сглажено, ≥30 стартов)",
                      xaxis=dict(title="Возраст пилота (лет)"),
                      yaxis=dict(title="Средняя доля финиша (поле=1.0)"),
                      height=450, margin=dict(l=60, r=30, t=80, b=60))
    figs.append(("age", "Возрастная кривая", fig))

    # 9. Домашний Гран-при
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=["Дома", "В стороне"],
        y=[home["podium_home_mean"] * 100, home["podium_away_mean"] * 100],
        marker_color=["#1f77b4", "#999999"],
        text=[f"{home['podium_home_mean']*100:.1f}%",
              f"{home['podium_away_mean']*100:.1f}%"], textposition="outside"))
    fig.update_layout(
        title=f"Эффект домашнего Гран-при: доля подиумов "
              f"(парный t-тест p = {home['podium_t_pvalue']:.2f}; "
              f"средний выигрыш в позициях = {home['mean_advantage_positions']:.2f}, "
              f"p = {home['t_pvalue']:.2f})",
        yaxis=dict(title="Доля подиумов, %", range=[0, 25]),
        height=420, margin=dict(l=60, r=30, t=110, b=40))
    figs.append(("home", "Гипотезы: домашний GP", fig))

    # 10. Переходы в команды
    mv = move["moves"]
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=mv["rank_change"], y=mv["finish_delta"], mode="markers",
        text=mv["name"] + " (" + mv["year"].astype(str) + ")",
        hovertemplate="%{text}<br>смена силы команды: %{x:.0f} рангов"
        "<br>Δ среднего финиша: %{y:.2f}<extra></extra>",
        marker=dict(size=7, color="#1f77b4", opacity=0.6)))
    xs = [mv["rank_change"].min(), mv["rank_change"].max()]
    ys = [move["intercept"] + move["slope_positions_per_rank"] * x for x in xs]
    fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", name="регрессия",
                             line=dict(color="#d62728", width=2)))
    fig.update_layout(
        title=f"Переходы пилотов между командами: сила новой команды vs "
              f"изменение результата (n={move['moves_tested']}, "
              f"R²={move['r2']:.2f}, p<0.001)",
        xaxis=dict(title="Улучшение команды (+ = в более сильную)"),
        yaxis=dict(title="Δ среднего финиша (− = лучше)"),
        height=460, margin=dict(l=60, r=30, t=80, b=50))
    figs.append(("move", "Гипотезы: смена команды", fig))

    # ---- сборка HTML ----
    nav = "".join(
        f'<a href="#{fid}" style="display:inline-block;margin:4px 8px;'
        f'padding:6px 12px;background:#1f3b57;color:white;border-radius:6px;'
        f'text-decoration:none;font-size:14px;">{title}</a>'
        for fid, title, _ in figs)
    sections = []
    for fid, title, fig in figs:
        div = fig_to_html(fig, output_type="div", include_plotlyjs=False,
                          config={"displaylogo": False})
        sections.append(
            f'<section id="{fid}" style="margin:30px 0;">'
            f'<h2 style="color:#1f3b57;">{title}</h2>{div}</section>')
    html = f"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<title>F1 1950–2026: аналитический дашборд</title>
<script>{get_plotlyjs()}</script>
<style>body{{font-family:Segoe UI,Arial,sans-serif;margin:0;background:#f5f7fa;}}
header{{background:#1f3b57;color:white;padding:18px 30px;}}
nav{{padding:12px 30px;background:#e8edf2;position:sticky;top:0;}}
main{{padding:10px 30px 60px;max-width:1200px;margin:auto;}}
</style></head><body>
<header><h1 style="margin:0;">Формула-1, 1950–2026: исторический анализ
выступлений гонщиков</h1>
<p style="margin:6px 0 0;">Интерактивный дашборд. Наведите курсор на точки —
появятся точные значения. Данные: F1DB v2026.23.0.</p></header>
<nav>{nav}</nav>
<main>{''.join(sections)}</main>
</body></html>"""
    DASHBOARD_PATH.write_text(html, encoding="utf-8")
    return DASHBOARD_PATH