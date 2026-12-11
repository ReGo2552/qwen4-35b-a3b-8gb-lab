"""Автономный интерактивный HTML-дашборд (Plotly) в output/dashboard.html."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

OUT = Path("output/dashboard.html")
COLORS = {"blue": "#4c72b0", "red": "#c44e52", "green": "#55a868",
          "orange": "#dd8452", "gray": "#8c8c8c", "purple": "#8172b3"}


def _fig(title: str, subtitle: str | None = None) -> go.Figure:
    fig = go.Figure()
    fig.update_layout(
        title=dict(text=title, x=0.02, font=dict(size=16)),
        template="plotly_white", margin=dict(l=60, r=30, t=70, b=50),
        hovermode="closest", legend=dict(orientation="h", y=-0.2),
    )
    if subtitle:
        fig.add_annotation(text=subtitle, x=0, y=-0.14, xref="paper",
                           yref="paper", showarrow=False,
                           font=dict(size=10, color="#777"))
    return fig


def build(b1, b2, b3, b4, b5, b6) -> str:
    plots: list[tuple[str, str, go.Figure]] = []

    # --- блок 1 -----------------------------------------------------------
    y = b1["yearly"].sort_values("year")
    fig = _fig("Календарь и состав пелотона по годам",
               "Все championship-гонки 1950-2026, Indianapolis 500 исключён")
    fig.add_trace(go.Scatter(x=y["year"], y=y["races"], name="Гонок в сезоне",
                             line=dict(color=COLORS["blue"])))
    fig.add_trace(go.Scatter(x=y["year"], y=y["entries"], name="Гонщиков в сезоне",
                             line=dict(color=COLORS["red"], dash="dot"),
                             yaxis="y2"))
    fig.update_layout(yaxis=dict(title="Гонок"), yaxis2=dict(title="Гонщиков",
                      overlaying="y", side="right"))
    plots.append(("era", "Эволюция Формулы-1", fig))

    fig = _fig("DNF-рейт и структура причин сходов",
               "Доли причин — среди всех сходов сезона; DNF-рейт — среди стартовавших")
    other = (1 - y["mechanical_share"] - y["accident_share"]).clip(lower=0) * 100
    fig.add_trace(go.Scatter(x=y["year"], y=y["mechanical_share"] * 100,
                             name="Механические", stackgroup="one",
                             line=dict(width=0.5),
                             fillcolor=COLORS["blue"]))
    fig.add_trace(go.Scatter(x=y["year"], y=y["accident_share"] * 100,
                             name="Аварии/ошибки", stackgroup="one",
                             line=dict(width=0.5), fillcolor=COLORS["orange"]))
    fig.add_trace(go.Scatter(x=y["year"], y=other, name="Прочее", stackgroup="one",
                             line=dict(width=0.5), fillcolor="#d9d9d9"))
    fig.add_trace(go.Scatter(x=y["year"], y=y["dnf_rate"] * 100, name="DNF-рейт, %",
                             line=dict(color="black", width=2), yaxis="y2"))
    fig.update_layout(yaxis=dict(title="Доля причин, %", range=[0, 100]),
                      yaxis2=dict(title="DNF, %", overlaying="y", side="right",
                                  range=[0, 70]))
    plots.append(("era", "Эволюция Формулы-1", fig))

    fig = _fig("Возрастной профиль: пелотон, дебюты, победители",
               "Тонкие линии — по годам; толстые — 3-летнее среднее")
    for col, color, label in [("avg_peloton_age", COLORS["blue"], "Пелотон"),
                              ("debut_avg_age", COLORS["green"], "Дебют"),
                              ("winner_avg_age", COLORS["red"], "Победители")]:
        fig.add_trace(go.Scatter(x=y["year"], y=y[col], name=label,
                                 line=dict(color=color, width=1), opacity=0.4,
                                 showlegend=False))
        fig.add_trace(go.Scatter(x=y["year"],
                                 y=y[col].rolling(3, center=True, min_periods=1).mean(),
                                 name=label, line=dict(color=color, width=3)))
    fig.update_layout(yaxis=dict(title="Возраст, лет"))
    plots.append(("era", "Эволюция Формулы-1", fig))

    # --- блок 2 -----------------------------------------------------------
    ranked = b2["ranked"].head(15).iloc[::-1]
    fig = _fig("Head-to-head с напарниками: топ-15 по доминированию",
               "Порог: >= 3 сезона и 60 совместных стартов; "
               "позиции: чем больше, тем сильнее превосходство")
    fig.add_trace(go.Scatter(x=ranked["grid_edge"], y=ranked["driver"].str.title(),
                             mode="markers+text", name="Квалификация",
                             text=[f"{v:.1f}" for v in ranked["grid_edge"]],
                             textposition="top center",
                             marker=dict(color=COLORS["blue"], size=11)))
    fig.add_trace(go.Scatter(x=ranked["finish_edge"], y=ranked["driver"].str.title(),
                             mode="markers+text", name="Гонка",
                             text=[f"{v:.1f}" for v in ranked["finish_edge"]],
                             textposition="bottom center",
                             marker=dict(color=COLORS["red"], size=11)))
    fig.update_layout(xaxis=dict(title="Превосходство над напарником, позиций"),
                      yaxis=dict(automargin=True))
    plots.append(("h2h", "Пилот vs машина", fig))

    adj = b2["raw_vs_adjusted"].dropna(subset=["adjusted_rating"]).head(60)
    fig = _fig("Сырой head-to-head vs итеративный рейтинг с контролем силы команды",
               f"Spearman между двумя рейтингами: {b2['spearman_raw_vs_adjusted']}")
    fig.add_trace(go.Scatter(x=adj["dominance_score"], y=adj["adjusted_rating"],
                             mode="markers",
                             text=adj["driver"].str.title(),
                             marker=dict(color=COLORS["purple"], size=9)))
    fig.update_layout(xaxis=dict(title="Dominance score (сырой H2H, ниже=лучше)"),
                      yaxis=dict(title="Итеративный рейтинг (выше=лучше)"))
    plots.append(("h2h", "Пилот vs машина", fig))

    # --- блок 3 -----------------------------------------------------------
    ranks = b3["rankings_top15"]
    fig = make_subplots(rows=1, cols=3,
                        subplot_titles=["Сырые очки", "Современная шкала",
                                        "Win-rate (200+ стартов)"])
    short = lambda s: s.str.title().str.split().str[-1]
    for c, (col, name) in enumerate(zip(ranks.columns,
                                        ["Сырые очки", "Совр. шкала", "Win-rate"])):
        for i, nm in enumerate(short(ranks[col])):
            fig.add_trace(go.Scatter(x=[i], y=[len(ranks) - i], mode="markers+text",
                                     text=[nm], textposition="middle right",
                                     marker=dict(size=8,
                                                 color=[COLORS["blue"], COLORS["green"],
                                                        COLORS["red"]][c]),
                                     showlegend=(c == 0), name=name,
                                     hoverinfo="text",
                                     textfont=dict(size=9)),
                          row=1, col=c + 1)
    fig.update_layout(height=520, title="Топ-15 по трем нормализациям эпох")
    plots.append(("norm", "Сравнение эпох", fig))

    # --- блок 4 -----------------------------------------------------------
    d = b4["by_decade"]
    fig = _fig("Вероятность победы по стартовой позиции (по десятилетиям)",
               "Все стартовавшие гонщики 1950-2026")
    x = d["decade"].astype(str) + "-е"
    fig.add_trace(go.Scatter(x=x, y=d["pole_to_win_rate"], name="С поула",
                             mode="lines+markers+text",
                             text=[f"{v:.0f}%" for v in d["pole_to_win_rate"]],
                             textposition="top center"))
    fig.add_trace(go.Scatter(x=x, y=d["front_row_to_win_rate"], name="С 1-го ряда",
                             mode="lines+markers"))
    fig.add_trace(go.Scatter(x=x, y=d["front_row_to_podium_rate"],
                             name="Пьедестал с 1-го ряда", mode="lines+markers"))
    fig.update_layout(yaxis=dict(title="% стартов с данной позиции"))
    plots.append(("quali", "Квалификация vs гонка", fig))

    drv = b4["drivers"]
    fig = _fig("Средняя стартовая позиция vs средняя позиция финиша",
               "Размер точки — число стартов; ниже диагонали гонщик лучше финиширует, "
               "чем стартовал")
    fig.add_trace(go.Scatter(x=drv["avg_grid"], y=drv["avg_finish"],
                             mode="markers",
                             text=drv["full_name"].str.title(),
                             marker=dict(size=drv["starts"] * 0.25,
                                         color=COLORS["blue"], opacity=0.6)))
    fig.add_trace(go.Scatter(x=[0, 20], y=[0, 20], mode="lines", name="y=x",
                             line=dict(color="gray", dash="dash")))
    fig.update_layout(xaxis=dict(title="Средний старт"),
                      yaxis=dict(title="Средний финиш (классифицированные)"))
    plots.append(("quali", "Квалификация vs гонка", fig))

    # --- блок 5 -----------------------------------------------------------
    fig = _fig("Возрастная кривая результативности по эпохам",
               "Очки за старт по современной шкале; бины с n<300 скрыты")
    colors = {"1950-1979": COLORS["blue"], "1980-2009": COLORS["orange"],
              "2010-2026": COLORS["green"]}
    for era, g in b5["curve"].groupby("era"):
        g = g[g["n"] >= 300].sort_values("age_bin")
        fig.add_trace(go.Scatter(x=g["age_bin"], y=g["points_per_start"],
                                 name=era, mode="lines",
                                 line=dict(color=colors[era], width=3)))
    fig.update_layout(xaxis=dict(title="Возраст, лет"),
                      yaxis=dict(title="Очки за старт"))
    plots.append(("age", "Возраст и долголетие", fig))

    long = b5["longevity"].head(12).iloc[::-1]
    fig = _fig("Долголетие: максимум подряд сезонов не ниже 50% пика",
               "Сезоны с >= 8 старта; порог — 50% от лучшего modern-PPR в карьере")
    fig.add_trace(go.Bar(y=long["full_name"].str.title(),
                         x=long["peak_consecutive_seasons"],
                         orientation="h", marker_color=COLORS["green"],
                         text=long["peak_consecutive_seasons"],
                         textposition="outside"))
    fig.update_layout(xaxis=dict(title="Сезонов подряд"),
                      yaxis=dict(automargin=True))
    plots.append(("age", "Возраст и долголетие", fig))

    # --- блок 6 -----------------------------------------------------------
    t = b6["home_effect_table"]
    fig = _fig("Гипотеза 1: домашний Гран-при",
               f"Home starts: {b6['home_effect_extra']['n_home_starts']}, "
               f"away: {b6['home_effect_extra']['n_away_starts']}; z-тест долей")
    fig.add_trace(go.Bar(name="Дома", x=["Podium rate", "Win rate"],
                         y=(t["home"] * 100).round(2), marker_color=COLORS["blue"],
                         text=(t["home"] * 100).round(2), texttemplate="%{text}%"))
    fig.add_trace(go.Bar(name="Прочие GP", x=["Podium rate", "Win rate"],
                         y=(t["away"] * 100).round(2), marker_color="#cfcfcf",
                         text=(t["away"] * 100).round(2), texttemplate="%{text}%"))
    fig.update_layout(barmode="group", yaxis=dict(title="% стартов"))
    plots.append(("hyp", "Гипотезы", fig))

    fl = b6["fl_by_bucket"].copy()
    order = ["<2014 (контекст)", "2014-2018 (без бонуса)",
             "2019-2022 (бонус за FL)", "2023+ (бонус отменен)"]
    fl["bucket"] = pd.Categorical(fl["bucket"], order, ordered=True)
    fl = fl.sort_values("bucket")
    fig = _fig("Гипотеза 2: бонусное очко за быстрый круг (2019-2022)",
               f"z={b6['fl_test']['z']:.2f}, p={b6['fl_test']['p_value']:.2f} — "
               "эффект не обнаружен")
    fig.add_trace(go.Bar(x=fl["bucket"].astype(str), y=fl["fl_rate"],
                         marker_color=[COLORS["gray"], COLORS["blue"],
                                       COLORS["red"], COLORS["blue"]],
                         text=[f"{v}% (n={n})" for v, n in zip(fl["fl_rate"], fl["races"])],
                         textposition="outside"))
    fig.update_layout(yaxis=dict(title="% гонок с быстрым кругом", range=[90, 102]))
    plots.append(("hyp", "Гипотезы", fig))

    # --- сборка HTML ------------------------------------------------------
    sections: dict[str, list[go.Figure]] = {}
    for key, _, f in plots:
        sections.setdefault(key, []).append(f)
    titles = {"era": "1. Эволюция Формулы-1 по эпохам",
              "h2h": "2. Пилот vs машина: head-to-head с напарниками",
              "norm": "3. Сравнение гонщиков разных эпох",
              "quali": "4. Суббота vs воскресенье",
              "age": "5. Возрастная кривая и долголетие",
              "hyp": "6. Проверка гипотез"}

    divs = []
    first = True
    for key, figs in sections.items():
        nav = f'<a href="#{key}">{titles[key]}</a>'
        divs.append(f'<section id="{key}"><h2>{titles[key]}</h2>{nav_hidden(key)}')
        for i, f in enumerate(figs):
            pid = f"{key}_{i}"
            html = f.to_html(full_html=False, include_plotlyjs=("inline" if first
                                                                else False),
                             div_id=pid, config={"displaylogo": False})
            first = False
            divs.append(f'<div class="plot">{html}</div>')
        divs.append("</section>")

    nav = " | ".join(f'<a href="#{k}">{titles[k]}</a>' for k in sections)
    html = f"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<title>F1 1950-2026: исторический анализ выступлений гонщиков</title>
<style>
 body {{font-family: -apple-system, 'Segoe UI', Roboto, sans-serif; margin: 0;
       background:#fafafa; color:#222}}
 header {{background:#111; color:#fff; padding:18px 28px}}
 header h1 {{margin:0 0 8px; font-size:22px}}
 nav {{padding:10px 28px; background:#222; position:sticky; top:0; z-index:10}}
 nav a {{color:#9fd3ff; text-decoration:none; margin-right:16px; font-size:13px}}
 nav a:hover {{text-decoration:underline}}
 section {{padding: 8px 28px 24px}}
 h2 {{border-bottom:2px solid #ddd; padding-bottom:6px}}
 .plot {{background:#fff; border:1px solid #e5e5e5; border-radius:8px;
        margin:16px 0; padding:8px}}
 footer {{padding:20px 28px; color:#777; font-size:12px}}
</style></head><body>
<header><h1>Исторический анализ выступлений гонщиков Формулы-1, 1950-2026</h1>
<div>Данные: F1DB v2026.23.0 (data/f1db.db). Indianapolis 500 (1950-1960) исключён
из основного анализа. Отчет и таблицы метрик: REPORT.md, output/metrics/.</div></header>
<nav>{nav}</nav>
{''.join(divs)}
<footer>Сгенерировано src/dashboard.py из данных F1DB. Все графики интерактивны:
наведите курсор на точку, zoom колесом, двойной клик — сброс.</footer>
</body></html>"""
    return html


def nav_hidden(key: str) -> str:
    return ""