"""Статичные PNG-графики (150-200 DPI) в output/charts/."""
from __future__ import annotations

import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

plt.rcParams.update(
    {
        "figure.dpi": 100,
        "savefig.dpi": 175,
        "font.size": 10,
        "axes.grid": True,
        "grid.alpha": 0.3,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "legend.frameon": False,
    }
)

PALETTE = sns.color_palette("husl", 8)


def _save(fig, path):
    fig.tight_layout()
    fig.savefig(path, dpi=175, bbox_inches="tight")
    plt.close(fig)


# 1. Эволюция производительности F1 -> A5 -> B1-B5
def chart_bench_evolution(bench: pd.DataFrame, out_dir: str):
    fig, ax = plt.subplots(figsize=(11, 5.5))
    x = np.arange(len(bench))
    labels = [n.split("_")[0] for n in bench["name"]]
    w = 0.38
    ax.bar(x - w / 2, bench["short_decode_tps"], w, label="Короткий decode, tok/s", color="#4C72B0")
    ax.bar(x + w / 2, bench["long_decode_tps"], w, label="Длинный decode (после 38-55K промпта), tok/s", color="#DD8452")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=0)
    ax.set_ylabel("tok/s")
    ax.set_xlabel("Конфигурация (F — дефолт Strata/тюнинг RAM_KEEP, A — агентные профили, B — Basalt)")
    ax.set_ylim(0, max(bench["short_decode_tps"].max(), bench["long_decode_tps"].max()) * 1.15)
    for i, v in enumerate(bench["long_prefill_tps"]):
        if pd.notna(v):
            ax.text(i, max(bench["short_decode_tps"].iloc[i], bench["long_decode_tps"].iloc[i]) + 2,
                    f"{v:.0f}", ha="center", fontsize=7.5, color="#555")
    ax.set_title("Decode tok/s по конфигурациям (числа сверху — long prefill tok/s)")
    ax.legend(loc="upper left")
    fig.text(0.01, 0.01, "Разные probe-данные у F/A (11.4K токен) и B (55K токенов) — см. REPORT.md", fontsize=7, color="#888")
    _save(fig, os.path.join(out_dir, "01_bench_evolution.png"))


# 2. Basalt: RU vs Go короткие промпты + длинный, acceptance
def chart_basalt_accept(bench: pd.DataFrame, out_dir: str):
    b = bench[bench["family"] == "Basalt"].copy()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.8))
    x = np.arange(len(b))
    labels = [n.split("_")[0] for n in b["name"]]
    ax1.bar(x - 0.2, b["short_ru_decode_tps"], 0.2, label="RU-проза", color="#4C72B0")
    ax1.bar(x, b["short_decode_tps"], 0.2, label="Go-код", color="#55A868")
    ax1.bar(x + 0.2, b["long_decode_tps"], 0.2, label="Длинный Go (55K)", color="#DD8452")
    ax1.set_xticks(x, labels)
    ax1.set_ylabel("decode, tok/s")
    ax1.set_title("Basalt: decode tok/s по типам probe")
    ax1.set_ylim(0, b[["short_ru_decode_tps", "short_decode_tps", "long_decode_tps"]].values.max() * 1.15)
    ax1.legend(loc="upper right")

    ax2.bar(x - 0.2, b["short_ru_accept_pct"], 0.2, label="RU-принятие, %", color="#4C72B0")
    ax2.bar(x, b["short_go_accept_pct"], 0.2, label="Go-принятие, %", color="#55A868")
    ax2.bar(x + 0.2, b["long_accept_pct"], 0.2, label="Длинный Go, %", color="#DD8452")
    ax2.set_xticks(x, labels)
    ax2.set_ylabel("принятие драфтов, %")
    ax2.set_ylim(0, 100)
    ax2.set_title("DFlash 2: доля принятых драфтов")
    ax2.legend(loc="upper left")
    fig.suptitle("Basalt B1-B5: код принятие драфтера выше на код-промптах", y=1.02)
    _save(fig, os.path.join(out_dir, "02_basalt_acceptance.png"))


# 3. VRAM expert-слоты и свободная RAM по конфигурациям
def chart_bench_memory(bench: pd.DataFrame, out_dir: str):
    fig, ax1 = plt.subplots(figsize=(10, 5))
    x = np.arange(len(bench))
    labels = [n.split("_")[0] for n in bench["name"]]
    ax1.bar(x, bench["vram_expert_gib"], 0.55, color="#8172B2", label="Эксперты в VRAM, GiB")
    ax1.set_ylabel("Эксперты в VRAM, GiB", color="#8172B2")
    ax1.set_ylim(0, bench["vram_expert_gib"].max() * 1.35)
    ax1.set_xticks(x, labels, rotation=45, ha="right")
    ax2 = ax1.twinx()
    ax2.plot(x, bench["free_ram_gib"], "o-", color="#C44E52", label="Свободная RAM, GiB")
    ax2.set_ylabel("Свободная RAM, GiB", color="#C44E52")
    ax2.set_ylim(0, max(bench["free_ram_gib"].max() * 1.25, 2))
    ax2.spines["right"].set_visible(True)
    lines1, l1 = ax1.get_legend_handles_labels()
    lines2, l2 = ax2.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, l1 + l2, loc="upper left")
    ax1.set_title("Slots экспертов в VRAM vs свободная RAM (F/A/B)")
    ax1.grid(alpha=0.3)
    _save(fig, os.path.join(out_dir, "03_bench_memory.png"))


# 4. reasoning_effort: low vs high
def chart_go_effort(effort: pd.DataFrame, out_dir: str):
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.8))
    modes = sorted(effort["mode"].unique())
    cases = sorted(effort["case"].unique())
    x = np.arange(len(cases))
    colors = {"low_b2048": "#C44E52", "high_b4096": "#55A868"}
    for j, m in enumerate(modes):
        sub = effort[effort["mode"] == m].set_index("case").reindex(cases)
        ax1.bar(x + (j - 0.5) * 0.4, sub["wall_sec"], 0.38, label=m, color=colors.get(m))
        ax2.bar(x + (j - 0.5) * 0.4, sub["completion_tokens"], 0.38, label=m, color=colors.get(m))
        for i, (ws, ok) in enumerate(zip(sub["wall_sec"], sub["go_build"])):
            ax1.text(x[i] + (j - 0.5) * 0.4, ws + 1, "PASS" if ok == "PASS" else "FAIL",
                     ha="center", fontsize=8, color="#333")
    ax1.set_xticks(x, cases)
    ax1.set_ylabel("wall, сек")
    ax1.set_title("reasoning_effort: wall-clock на Go-кейсах")
    ax1.set_ylim(0, effort["wall_sec"].max() * 1.2)
    ax1.legend()
    ax2.set_xticks(x, cases)
    ax2.set_ylabel("completion tokens")
    ax2.set_title("Объём генерации (включая reasoning)")
    ax2.set_ylim(0, effort["completion_tokens"].max() * 1.2)
    ax2.legend()
    fig.suptitle("Go-задачи: low effort экономит время, но ломает сборку чаще", y=1.02)
    _save(fig, os.path.join(out_dir, "04_go_effort.png"))


# 5. decode tok/s vs контекст
def chart_decode_vs_context(reqs: pd.DataFrame, reg: dict, out_dir: str):
    fig, ax = plt.subplots(figsize=(9, 5.5))
    ax.scatter(reqs["prompt_tokens"], reqs["decode_tps"], s=10, alpha=0.35, color="#4C72B0", label="запросы")
    xs = np.linspace(reqs["prompt_tokens"].min(), reqs["prompt_tokens"].max(), 100)
    ax.plot(xs, reg["intercept"] + reg["slope_per_1k_tokens"] * xs / 1000.0, "r-",
            lw=2, label=f"тренд: наклон {reg['slope_per_1k_tokens']:+.4f} tok/s на 1K токенов (p={reg['p_value']:.1e})")
    ax.set_xscale("log")
    ax.set_xlabel("Длина промпта, токенов (log)")
    ax.set_ylabel("decode, tok/s")
    ax.set_title(f"Decode tok/s vs длина контекста (Pearson r={reg['pearson_r']}, p={reg['pearson_p']:.1e})")
    ax.legend(loc="lower left")
    _save(fig, os.path.join(out_dir, "05_decode_vs_context.png"))


# 6. prefill tok/s vs контекст
def chart_prefill_vs_context(reqs: pd.DataFrame, reg: dict, out_dir: str):
    fig, ax = plt.subplots(figsize=(9, 5.5))
    ax.scatter(reqs["prompt_tokens"], reqs["prefill_tps"], s=10, alpha=0.35, color="#55A868", label="запросы")
    xs = np.linspace(reqs["prompt_tokens"].min(), reqs["prompt_tokens"].max(), 100)
    ax.plot(xs, reg["intercept"] + reg["slope_per_1k_tokens"] * xs / 1000.0, "r-",
            lw=2, label=f"тренд: наклон {reg['slope_per_1k_tokens']:+.4f} tok/s на 1K токенов")
    ax.set_xscale("log")
    ax.set_xlabel("Длина промпта, токенов (log)")
    ax.set_ylabel("prefill, tok/s")
    ax.set_title(f"Prefill tok/s vs длина промпта (Pearson r={reg['pearson_r']}, p={reg['p_value']:.1e})")
    ax.legend(loc="best")
    _save(fig, os.path.join(out_dir, "06_prefill_vs_context.png"))


# 7. acceptance + cache hit vs decode
def chart_accept_cache(reqs: pd.DataFrame, out_dir: str):
    fig, ax = plt.subplots(figsize=(9.5, 5.5))
    sc = ax.scatter(reqs["accept_rate_pct"], reqs["decode_tps"], c=reqs["cache_hit_pct"],
                    s=12, alpha=0.6, cmap="viridis")
    cb = fig.colorbar(sc, ax=ax, label="expert cache hit, %")
    cb.ax.yaxis.set_offset_position("left")
    ax.set_xlabel("Принятие драфтов DFlash 2, %")
    ax.set_ylabel("decode, tok/s")
    ax.set_title("Decode tok/s от acceptance и expert cache hit rate")
    _save(fig, os.path.join(out_dir, "07_accept_cache_decode.png"))


# 8. Heatmap инструментов по сессиям
def chart_tool_heatmap(mat: pd.DataFrame, err: pd.DataFrame, out_dir: str):
    fig, ax = plt.subplots(figsize=(11, 7.5))
    sns.heatmap(mat, annot=err.replace(0, pd.NA).astype("Int64").astype(str).where(err > 0),
                fmt="", cmap="YlGnBu", ax=ax, cbar_kws={"label": "число вызовов"})
    ax.set_title("Вызовы инструментов по сессиям (в клетках — число ошибок)")
    ax.set_xlabel("инструмент")
    ax.set_ylabel("сессия")
    ax.tick_params(axis="x", rotation=35)
    ax.grid(False)
    _save(fig, os.path.join(out_dir, "08_session_tools_heatmap.png"))


# 9. GPU vs non-GPU время по сессиям
def chart_gpu_stack(mapping: pd.DataFrame, out_dir: str):
    m = mapping.sort_values("gpu_s", ascending=False)
    fig, ax = plt.subplots(figsize=(11, 5.5))
    x = np.arange(len(m))
    ax.bar(x, m["decode_s"], 0.62, label="GPU: decode", color="#4C72B0")
    ax.bar(x, m["prefill_s"], 0.62, bottom=m["decode_s"], label="GPU: prefill", color="#8CB8E8")
    ax.bar(x, m["non_gpu_s"].clip(lower=0), 0.62, bottom=m["gpu_s"],
           label="не-GPU (инструменты, компиляция, паузы)", color="#DDDDDD", edgecolor="#999", lw=0.5)
    ax.set_xticks(x, m["session"], rotation=40, ha="right")
    ax.set_ylabel("секунды")
    ax.set_ylim(0, m["wall_s"].max() * 1.08)
    ax.legend(loc="upper right")
    ax.set_title("Wall-clock сессий: GPU-время Basalt против не-GPU времени")
    _save(fig, os.path.join(out_dir, "09_session_gpu_stack.png"))


# 10. Таймлайн контекста и RAM-событий
def chart_context_ram_timeline(reqs: pd.DataFrame, events: pd.DataFrame, out_dir: str):
    fig, ax = plt.subplots(figsize=(12, 5.5))
    ax.plot(reqs["time_local"], reqs["prompt_tokens"] / 1000.0, "-", lw=0.7, color="#4C72B0",
            label="контекст запроса, K токенов")
    ram = events[events["event"].isin(["ram_low", "ram_critical"])]
    ax.eventplot([ram["time_local"]], colors="#C44E52", linelengths=0.9, label="RAM low/critical")
    park = events[events["event"].isin(["park_kv", "park_kv_faulted"])]
    ax.eventplot([park["time_local"]], colors="#DD8452", linelengths=0.7, label="park KV")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m %H:%M"))
    ax.set_ylabel("длина контекста, K токенов")
    ax.set_xlabel("локальное время (UTC+7)")
    ax.set_title("Контекст запросов Basalt и события давления на RAM / парковки KV")
    ax.legend(loc="upper left")
    _save(fig, os.path.join(out_dir, "10_context_ram_timeline.png"))


# 11. Boxplot decode tok/s по доменам сессий
def chart_tps_boxplot(reqs: pd.DataFrame, mapping: pd.DataFrame, out_dir: str):
    # привязка запросов к домену через окна сессий
    parts = []
    for _, s in mapping.iterrows():
        w = reqs[(reqs["time_local"] >= s["local_start"]) & (reqs["time_local"] <= s["local_end"])]
        if len(w):
            parts.append(w.assign(domain=s["domain"]))
    if parts:
        data = pd.concat(parts)
        order = data.groupby("domain")["decode_tps"].median().sort_values(ascending=False).index
    else:
        data = reqs.assign(domain="все")
        order = ["все"]
    fig, ax = plt.subplots(figsize=(10, 5.5))
    sns.boxplot(data=data, x="domain", y="decode_tps", order=order, ax=ax, palette="Set2",
                flierprops={"marker": ".", "ms": 4, "alpha": 0.4})
    ax.set_ylabel("decode, tok/s")
    ax.set_xlabel("домен задачи (по сессиям)")
    ax.set_title("Распределение decode tok/s по доменам агентных задач")
    ax.tick_params(axis="x", rotation=20)
    _save(fig, os.path.join(out_dir, "11_tps_boxplot_domains.png"))


# 12. Ошибки инструментов: категории
def chart_errors(errs: pd.DataFrame, out_dir: str):
    fig, ax = plt.subplots(figsize=(10, 5.5))
    cats = errs["category"].value_counts()
    top_sess = errs["session"].value_counts()
    x = np.arange(len(cats))
    ax.barh(x, cats.values, color=PALETTE[: len(cats)])
    ax.set_yticks(x, cats.index)
    ax.invert_yaxis()
    ax.set_xlabel("число ошибочных tool-вызовов")
    ax.set_title(f"Классификация ошибок инструментов (всего {len(errs)}), топ-сессия: {top_sess.index[0]} ({top_sess.iloc[0]})")
    ax.set_xlim(0, cats.max() * 1.15)
    _save(fig, os.path.join(out_dir, "12_tool_error_categories.png"))


def build_all(out_dir: str, bench, effort, reqs, events, sess, calls, mapping, reg, errs, stats_tests):
    os.makedirs(out_dir, exist_ok=True)
    chart_bench_evolution(bench, out_dir)
    chart_basalt_accept(bench, out_dir)
    chart_bench_memory(bench, out_dir)
    chart_go_effort(effort, out_dir)
    chart_decode_vs_context(reqs, reg["decode_tps_vs_context"], out_dir)
    chart_prefill_vs_context(reqs, reg["prefill_tps_vs_context"], out_dir)
    chart_accept_cache(reqs, out_dir)
    from analyze import tool_heatmap

    mat, err_mat = tool_heatmap(calls)
    chart_tool_heatmap(mat, err_mat, out_dir)
    chart_gpu_stack(mapping, out_dir)
    chart_context_ram_timeline(reqs, events, out_dir)
    chart_tps_boxplot(reqs, mapping, out_dir)
    chart_errors(errs, out_dir)
    files = sorted(os.listdir(out_dir))
    return files