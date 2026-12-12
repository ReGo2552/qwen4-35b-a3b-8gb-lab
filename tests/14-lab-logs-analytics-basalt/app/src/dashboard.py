"""Автономный интерактивный HTML-дашборд (Plotly, inline JS один раз)."""
from __future__ import annotations

import os

import plotly.graph_objects as go
from plotly.subplots import make_subplots

_PLOTLY_JS_CACHE = {}


def _plotly_js() -> str:
    if "js" not in _PLOTLY_JS_CACHE:
        import plotly

        js_path = os.path.join(os.path.dirname(plotly.__file__), "package_data", "plotly.min.js")
        with open(js_path, encoding="utf-8") as fh:
            _PLOTLY_JS_CACHE["js"] = fh.read()
    return _PLOTLY_JS_CACHE["js"]


def _base(title):
    fig = go.Figure()
    fig.update_layout(
        title=title, template="plotly_white",
        margin=dict(l=60, r=50, t=70, b=60), hovermode="closest",
        legend=dict(orientation="h", y=1.12),
    )
    return fig


def _figs(bench, effort, reqs, events, sess, mapping, errs, reg):
    out = {"bench": [], "engine": [], "sessions": [], "errors": []}
    x = bench["name"].str.split("_").str[0]
    # строковое представление времени для тултипов (избегаем зависимостей от date_format)
    reqs = reqs.copy()
    events = events.copy()
    reqs["time_str"] = reqs["time_local"].dt.strftime("%d.%m %H:%M:%S")
    events["time_str"] = events["time_local"].dt.strftime("%d.%m %H:%M:%S")

    # 1.1 эволюция decode
    fig = _base("Эволюция decode tok/s: Strata F1-F5 → A1-A5 → Basalt B1-B5")
    fig.add_bar(x=x, y=bench["short_decode_tps"], name="короткий decode tok/s", marker_color="#4C72B0",
                customdata=bench[["name", "context"]],
                hovertemplate="%{x}: %{y:.1f} tok/s<br>%{customdata[0]} (%{customdata[1]})<extra></extra>")
    fig.add_bar(x=x, y=bench["long_decode_tps"], name="длинный decode tok/s", marker_color="#DD8452",
                customdata=bench[["name", "long_prompt_tokens", "long_prefill_tps"]],
                hovertemplate="%{x}: %{y:.1f} tok/s<br>%{customdata[0]}, промпт %{customdata[1]} ток, "
                              "prefill %{customdata[2]:.0f} tok/s<extra></extra>")
    fig.update_layout(barmode="group", yaxis_title="tok/s", xaxis_title="конфигурация")
    out["bench"].append(fig)

    # 1.2 Basalt decode + acceptance
    bx = bench[bench["family"] == "Basalt"]
    bxx = bx["name"].str.split("_").str[0]
    fig = _base("Basalt B1-B5: decode tok/s (бары) и принятие DFlash 2 RU (линия)")
    fig.add_bar(x=bxx, y=bx["short_ru_decode_tps"], name="RU decode tok/s", marker_color="#4C72B0")
    fig.add_bar(x=bxx, y=bx["short_decode_tps"], name="Go decode tok/s", marker_color="#55A868")
    fig.add_bar(x=bxx, y=bx["long_decode_tps"], name="Длинный Go tok/s", marker_color="#DD8452")
    fig.add_trace(go.Scatter(x=bxx, y=bx["short_ru_accept_pct"], name="RU accept %", yaxis="y2",
                             mode="lines+markers", line=dict(color="#C44E52")))
    fig.add_trace(go.Scatter(x=bxx, y=bx["short_go_accept_pct"], name="Go accept %", yaxis="y2",
                             mode="lines+markers", line=dict(color="#8B2E2E")))
    fig.update_layout(yaxis2=dict(overlaying="y", side="right", range=[0, 100], title="принятие, %"),
                      yaxis_title="tok/s", barmode="group",
                      legend=dict(orientation="h", y=-0.25))
    out["bench"].append(fig)

    # 1.3 память
    fig = _base("Эксперты в VRAM (GiB, бары) vs свободная RAM (GiB, линия)")
    fig.add_bar(x=x, y=bench["vram_expert_gib"], name="эксперты VRAM GiB", marker_color="#8172B2")
    fig.add_trace(go.Scatter(x=x, y=bench["free_ram_gib"], name="свободная RAM GiB", yaxis="y2",
                             mode="lines+markers", line=dict(color="#C44E52")))
    fig.update_layout(yaxis2=dict(overlaying="y", side="right", title="RAM GiB"), barmode="group",
                      legend=dict(orientation="h", y=-0.25))
    out["bench"].append(fig)

    # 1.4 go effort
    fe = make_subplots(specs=[[{"secondary_y": True}]])
    for mode, color in (("low_b2048", "#C44E52"), ("high_b4096", "#55A868")):
        sub = effort[effort["mode"] == mode]
        fe.add_trace(go.Bar(x=sub["case"], y=sub["wall_sec"], name=f"{mode}: wall сек", marker_color=color,
                            customdata=sub[["completion_tokens", "go_build", "error"]],
                            hovertemplate="%{x}: %{y:.1f} сек<br>токенов: %{customdata[0]}<br>go build: "
                                          "%{customdata[1]}<br>%{customdata[2]:.0}<extra></extra>"),
                     row=1, col=1)
        fe.add_trace(go.Bar(x=sub["case"], y=sub["completion_tokens"], name=f"{mode}: completion токены",
                            marker_color=color, opacity=0.5), row=1, col=1)
    fe.update_layout(barmode="group", title_text="reasoning_effort low vs high на Go-кейсах (столбики FAIL — ошибка сборки)")
    out["bench"].append(fe)

    # 2.1 decode vs контекст
    fig = _base("Decode tok/s vs длина промпта (лог-шкала)")
    fig.add_trace(go.Scatter(x=reqs["prompt_tokens"], y=reqs["decode_tps"], mode="markers",
                             marker=dict(size=4, opacity=0.4, color="#4C72B0"),
                             customdata=reqs[["time_str", "generated_tokens", "accept_rate_pct", "cache_hit_pct",
                                              "prefill_tps"]],
                             hovertemplate="%{x:.0f} токенов<br>%{y:.1f} tok/s<br>%{customdata[0]}<br>"
                                           "ген: %{customdata[1]} ток<br>accept: %{customdata[2]:.1f}%<br>"
                                           "hit: %{customdata[3]:.1f}%<br>prefill: %{customdata[4]:.0f} tok/s<extra></extra>"))
    xs = list(reqs["prompt_tokens"].drop_duplicates().sort_values())[:500]
    r = reg["decode_tps_vs_context"]
    fig.add_trace(go.Scatter(x=xs, y=[r["intercept"] + r["slope_per_1k_tokens"] * v / 1000 for v in xs],
                             mode="lines", name="OLS тренд", line=dict(color="red", width=2)))
    fig.update_xaxes(type="log", title="длина промпта, токенов")
    fig.update_yaxes(title="decode tok/s")
    out["engine"].append(fig)

    # 2.2 prefill vs контекст
    fig = _base("Prefill tok/s vs длина промпта")
    fig.add_trace(go.Scatter(x=reqs["prompt_tokens"], y=reqs["prefill_tps"], mode="markers",
                             marker=dict(size=4, opacity=0.4, color="#55A868"),
                             customdata=reqs[["read_tokens", "prefill_ms", "reused_tokens"]],
                             hovertemplate="%{x:.0f} токенов всего<br>%{y:.0f} tok/s<br>прочитано %{customdata[0]} "
                                           "(повторно %{customdata[2]}), %{customdata[1]} мс<extra></extra>"))
    fig.update_xaxes(type="log", title="длина промпта, токенов")
    fig.update_yaxes(title="prefill tok/s")
    out["engine"].append(fig)

    # 2.3 accept/cache vs decode
    fig = _base("Decode tok/s: acceptance DFlash 2 (x) и expert cache hit (цвет)")
    fig.add_trace(go.Scatter(x=reqs["accept_rate_pct"], y=reqs["decode_tps"], mode="markers",
                             marker=dict(size=4, opacity=0.55, color=reqs["cache_hit_pct"],
                                         colorscale="Viridis", colorbar=dict(title="hit %")),
                             customdata=reqs[["prompt_tokens", "cache_hit_pct", "generated_tokens"]],
                             hovertemplate="accept %{x:.1f}%<br>%{y:.1f} tok/s<br>контекст %{customdata[0]} ток<br>"
                                           "hit %{customdata[1]:.1f}%<br>ген %{customdata[2]} ток<extra></extra>"))
    fig.update_xaxes(title="acceptance, %")
    fig.update_yaxes(title="decode tok/s")
    out["engine"].append(fig)

    # 2.4 таймлайн RAM
    fig = _base("Таймлайн контекста и событий давления на RAM (локальное время UTC+7)")
    fig.add_trace(go.Scatter(x=reqs["time_local"], y=reqs["prompt_tokens"] / 1000, mode="lines",
                             name="контекст, K токенов", line=dict(width=1),
                             customdata=reqs[["decode_tps", "generated_tokens", "time_str"]],
                             hovertemplate="%{customdata[2]}<br>%{y:.1f}K ток<br>%{customdata[0]:.1f} tok/s<extra></extra>"))
    ram = events[events["event"].isin(["ram_low", "ram_critical"])]
    fig.add_trace(go.Scatter(x=ram["time_local"], y=[0] * len(ram), mode="markers", name="RAM low/critical",
                             marker=dict(color="red", size=7, symbol="triangle-down"), text=ram["event"],
                             customdata=ram[["time_str"]],
                             hovertemplate="%{customdata[0]}: %{text}<extra></extra>"))
    park = events[events["event"].isin(["park_kv", "park_kv_faulted"])]
    fig.add_trace(go.Scatter(x=park["time_local"], y=[0] * len(park), mode="markers", name="park KV",
                             marker=dict(color="orange", size=5, symbol="diamond"), text=park["event"],
                             customdata=park[["time_str"]],
                             hovertemplate="%{customdata[0]}: %{text}<extra></extra>"))
    fig.update_yaxes(title="K токенов")
    fig.update_xaxes(tickformat="%d.%m %H:%M")
    out["engine"].append(fig)

    # 3.1 сессии: ходы + ошибки
    fig = make_subplots(rows=1, cols=2, horizontal_spacing=0.12,
                        subplot_titles=("Ходы ассистента и компакции", "Вызовы инструментов: успех/ошибка"))
    fig.add_trace(go.Bar(x=sess["session"], y=sess["assistant_turns"], name="ходы ассистента",
                         marker_color="#4C72B0", customdata=sess[["compactions", "wall_s"]],
                         hovertemplate="%{x}: %{y} ходов<br>компакций: %{customdata[0]}<br>wall: %{customdata[1]:.0f} сек<extra></extra>"),
                  row=1, col=1)
    fig.add_trace(go.Bar(x=sess["session"], y=sess["tool_calls"] - sess["tool_errors"], name="успешные вызовы",
                         marker_color="#55A868"), row=1, col=2)
    fig.add_trace(go.Bar(x=sess["session"], y=sess["tool_errors"], name="ошибки",
                         marker_color="#C44E52"), row=1, col=2)
    for c in (1, 2):
        fig.update_xaxes(tickangle=40, row=1, col=c)
    fig.update_layout(barmode="group", title_text="Сравнение 16 сессий pi")
    out["sessions"].append(fig)

    # 3.2 GPU stack
    m = mapping.sort_values("gpu_s", ascending=False)
    fig = _base("Wall-clock сессий: GPU-время Basalt (prefill+decode) против не-GPU")
    fig.add_bar(x=m["session"], y=m["decode_s"], name="GPU decode", marker_color="#4C72B0",
                customdata=m[["requests_in_window", "generated_tokens_window"]],
                hovertemplate="%{x}: %{y:.0f} сек decode<br>запросов: %{customdata[0]}, токенов: %{customdata[1]:,}<extra></extra>")
    fig.add_bar(x=m["session"], y=m["prefill_s"], name="GPU prefill", marker_color="#8CB8E8",
                customdata=m[["prefill_share_of_gpu_pct"]],
                hovertemplate="%{x}: %{y:.0f} сек prefill (%{customdata[0]:.1f}% GPU-времени)<extra></extra>")
    fig.add_bar(x=m["session"], y=m["non_gpu_s"].clip(lower=0), name="не-GPU (инструменты/паузы)",
                marker_color="#BBBBBB", customdata=m[["non_gpu_share_pct"]],
                hovertemplate="%{x}: %{y:.0f} сек (%{customdata[0]:.1f}% wall)<extra></extra>")
    fig.update_layout(barmode="stack", yaxis_title="секунды")
    fig.update_xaxes(tickangle=40)
    out["sessions"].append(fig)

    # 4.1 ошибки
    fig = _base("Категории ошибок инструментов")
    cats = errs["category"].value_counts()
    fig.add_bar(x=cats.index, y=cats.values, marker_color="#C44E52",
                customdata=cats.index, hovertemplate="%{x}: %{y} ошибок<extra></extra>")
    fig.update_layout(yaxis_title="число ошибочных вызовов", legend=dict(orientation="h", y=-0.3))
    fig.update_xaxes(tickangle=20)
    out["errors"].append(fig)

    # 4.2 топ сессий по ошибкам
    fig = _base("Ошибки инструментов по сессиям (доля от всех вызовов)")
    es = sess.sort_values("error_rate_pct", ascending=False)
    fig.add_bar(x=es["session"], y=es["error_rate_pct"], marker_color="#DD8452",
                customdata=es[["tool_errors", "tool_calls"]],
                hovertemplate="%{x}: %{y:.1f}% (%{customdata[0]} из %{customdata[1]})<extra></extra>")
    fig.update_layout(yaxis_title="% ошибочных вызовов")
    fig.update_xaxes(tickangle=40)
    out["errors"].append(fig)
    return out


def build_dashboard(out_path: str, bench, effort, reqs, events, sess, mapping, errs, reg, tests, audit):
    figs = _figs(bench, effort, reqs, events, sess, mapping, errs, reg)

    kpis = [
        ("Запросов Basalt", f"{len(reqs)}"),
        ("Сессий pi", f"{len(sess)}"),
        ("Средний decode", f"{reqs['decode_tps'].mean():.1f} tok/s"),
        ("Медианный контекст", f"{reqs['prompt_tokens'].median() / 1000:.1f}K ток"),
        ("Событий RAM low/crit", f"{int(events['event'].isin(['ram_low', 'ram_critical']).sum())}"),
        ("Ошибок инструментов", f"{len(errs)}"),
        ("Средний acceptance", f"{reqs['accept_rate_pct'].mean():.1f}%"),
        ("Expert cache hit (медиана)", f"{reqs['cache_hit_pct'].median():.1f}%"),
    ]
    kpi_html = "".join(
        f'<div class="kpi"><div class="kpi-v">{v}</div><div class="kpi-l">{k}</div></div>' for k, v in kpis
    )

    sections = [
        ("bench", "1. Бенчмарки Strata vs Basalt"),
        ("engine", "2. Лог движка Basalt"),
        ("sessions", "3. Агентные сессии pi и GPU-время"),
        ("errors", "4. Ошибки и сбои агента"),
    ]
    nav = "".join(f'<a href="#{sid}">{title}</a>' for sid, title in sections)

    body, scripts = [], []
    for i, (sid, title) in enumerate(sections):
        body.append(f'<section id="{sid}"><h2>{title}</h2>')
        for fig in figs[sid]:
            div_id = f"fig{len(scripts)}"
            body.append(f"<div class='chart' id='{div_id}'></div>")
            scripts.append(
                f"Plotly.newPlot('{div_id}', {fig.to_json()}, "
                f"{{responsive: true}}, {{responsive: true, displaylogo: false}});"
            )
        body.append("</section>")

    html = f"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<title>Дашборд: телеметрия LLM-лаборатории</title>
<script>{_plotly_js()}</script>
<style>
body {{font-family: 'Segoe UI', Arial, sans-serif; margin:0; background:#f6f7f9; color:#222}}
header {{background:#1f2d3d; color:#fff; padding:18px 28px}}
header h1 {{margin:0 0 8px; font-size:21px}}
nav a {{color:#9fc5ff; margin-right:18px; text-decoration:none; font-size:14px}}
.kpis {{display:flex; flex-wrap:wrap; gap:12px; padding:16px 28px}}
.kpi {{background:#fff; border-radius:8px; padding:12px 18px; box-shadow:0 1px 3px rgba(0,0,0,.12); min-width:160px}}
.kpi-v {{font-size:20px; font-weight:700; color:#1f2d3d}}
.kpi-l {{font-size:12px; color:#667}}
section {{padding:8px 28px 24px}}
h2 {{border-bottom:2px solid #1f2d3d; padding-bottom:4px}}
.chart {{width:100%; height:520px; margin-bottom:24px}}
</style></head><body>
<header><h1>Телеметрия локальной LLM-лаборатории: Basalt v0.7.3 / Strata / сессии pi (Qwen4-35B-A3B, RTX 5060)</h1>
<nav>{nav}</nav></header>
<div class="kpis">{kpi_html}</div>
{''.join(body)}
<script>
{''.join(scripts)}
window.addEventListener('resize', () => {{
  document.querySelectorAll('.chart').forEach(el => {{ try {{ Plotly.Plots.resize(el); }} catch (e) {{}} }});
}});
</script>
</body></html>"""

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(html)
    return out_path