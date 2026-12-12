"""Статистический и инженерный анализ: бенчмарки, лога Basalt, сессий, гипотез."""
from __future__ import annotations

import json
import re

import numpy as np
import pandas as pd
from scipy import stats

from parse_logs import LOCAL_TZ, domain_of


# ------------------------------------------------------------------ бенчмарки

def load_benchmarks(bench_dir: str):
    fast = json.load(open(f"{bench_dir}/bench-fast-f1-f5.json", encoding="utf-8"))
    agent = json.load(open(f"{bench_dir}/bench-agent-a1-a5.json", encoding="utf-8"))
    vs = json.load(open(f"{bench_dir}/bench-basalt-vs-strata.json", encoding="utf-8"))
    effort = json.load(open(f"{bench_dir}/bench-go-effort.json", encoding="utf-8"))

    rows = []
    for rec, family in ((fast["results"], "Strata fast"), (agent["results"], "Strata agent")):
        for r in rec:
            rows.append(
                {
                    "family": family,
                    "name": r["name"],
                    "context": r.get("context"),
                    "kv": r.get("kv"),
                    "ram_keep_gib": r.get("ram_keep_gib"),
                    "free_ram_gib": r.get("free_ram_gb"),
                    "vram_expert_slots": r.get("vram_expert_slots"),
                    "vram_expert_gib": r.get("vram_expert_gib"),
                    "short_decode_tps": r.get("short_decode_tps"),
                    "short_cache_hit_pct": r.get("short_cache_hit_pct"),
                    "long_prompt_tokens": r.get("long_prompt_tokens"),
                    "long_prefill_tps": r.get("long_prefill_tps"),
                    "long_decode_tps": r.get("long_decode_tps"),
                    "long_wall_sec": r.get("long_wall_sec"),
                }
            )
    basalt_rows = []
    for r in vs["results"]:
        basalt_rows.append(
            {
                "family": "Basalt",
                "name": r["name"],
                "context": r.get("context"),
                "kv": r.get("kv"),
                "drafter": r.get("drafter"),
                "ple_io": r.get("ple_io"),
                "ram_reserve_mib": r.get("ram_reserve_mib"),
                "free_ram_gib": r.get("free_ram_gib"),
                "vram_expert_slots": r.get("vram_expert_gib", None) and r.get("vram_expert_slots"),
                "vram_expert_gib": r.get("vram_expert_gib"),
                "short_decode_tps": r.get("short_go_decode_tps"),  # Go-промпт, сопоставим с long-декодом
                "short_ru_decode_tps": r.get("short_ru_decode_tps"),
                "short_ru_accept_pct": r.get("short_ru_accept_pct"),
                "short_go_accept_pct": r.get("short_go_accept_pct"),
                "long_prefill_tps": r.get("long_prefill_tps"),
                "long_decode_tps": r.get("long_decode_tps"),
                "long_accept_pct": r.get("long_accept_pct"),
                "long_wall_sec": r.get("long_wall_sec"),
                "load_ready_sec": r.get("load_ready_sec"),
            }
        )
    bench = pd.concat([pd.DataFrame(rows), pd.DataFrame(basalt_rows)], ignore_index=True)

    effort_rows = []
    for r in effort["results"]:
        effort_rows.append(
            {
                "mode": r["mode"],
                "case": r["case"],
                "wall_sec": r["wall_sec"],
                "decode_tps": r["decode_tps"],
                "completion_tokens": r["completion_tokens"],
                "reasoning_chars": r["reasoning_chars"],
                "go_build": r["go_build"],
                "go_vet": r["go_vet"],
                "error": r.get("error", ""),
            }
        )
    effort_df = pd.DataFrame(effort_rows)
    return bench, effort_df, vs


# ------------------------------------------------------------------ движок Basalt

def engine_stats(reqs: pd.DataFrame, events: pd.DataFrame):
    """Регрессии tok/s от длины контекста + связь acceptance / cache hit с decode."""
    out = {}

    def lin(x, y, label):
        d = pd.DataFrame({"x": x, "y": y}).dropna()
        r = stats.pearsonr(d["x"], d["y"])
        sp = stats.spearmanr(d["x"], d["y"])
        reg = stats.linregress(d["x"], d["y"])
        return {
            "label": label,
            "n": int(len(d)),
            "pearson_r": round(float(r.statistic), 4),
            "pearson_p": float(r.pvalue),
            "spearman_rho": round(float(sp.statistic), 4),
            "slope_per_1k_tokens": round(float(reg.slope) * 1000.0, 5),
            "intercept": round(float(reg.intercept), 4),
            "p_value": float(reg.pvalue),
            "r2": round(float(reg.rvalue**2), 4),
        }

    out["decode_tps_vs_context"] = lin(reqs["prompt_tokens"], reqs["decode_tps"], "decode tok/s vs prompt tokens")
    out["prefill_tps_vs_context"] = lin(reqs["prompt_tokens"], reqs["prefill_tps"], "prefill tok/s vs prompt tokens")
    out["accept_vs_decode"] = lin(reqs["accept_rate_pct"], reqs["decode_tps"], "acceptance % vs decode tok/s")
    out["cachehit_vs_decode"] = lin(reqs["cache_hit_pct"], reqs["decode_tps"], "cache hit % vs decode tok/s")
    out["genlen_vs_accept"] = lin(reqs["generated_tokens"], reqs["accept_rate_pct"], "gen tokens vs acceptance %")

    # decode vs prefill-длина только по «холодным» запросам (read > 50% промпта)
    cold = reqs[reqs["read_tokens"] >= 0.5 * reqs["prompt_tokens"]]
    out["decode_tps_vs_context_cold"] = lin(
        cold["prompt_tokens"], cold["decode_tps"], "decode tok/s vs context (холодные запросы)"
    )
    return out


def ram_pressure_flags(reqs: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """Флаг давления на RAM для каждого запроса: RAM-событие между этим запросом и следующим (+120 с)."""
    reqs = reqs.sort_values("time_local").reset_index(drop=True)
    ram_ev = events[events["event"].isin(["ram_low", "ram_critical"])].sort_values("time_local")
    req_times = pd.DatetimeIndex(reqs["time_local"])
    lo = pd.DatetimeIndex(req_times - pd.Timedelta(seconds=60))
    hi = pd.DatetimeIndex(pd.Series(req_times).shift(-1).fillna(pd.Series(req_times + pd.Timedelta(seconds=300)))
                          .to_numpy())
    ev = pd.DatetimeIndex(ram_ev["time_local"])
    flags = np.zeros(len(reqs))
    if len(ev):
        ev_arr = ev.to_numpy().astype("datetime64[ns]")
        lo_arr = lo.to_numpy().astype("datetime64[ns]")
        hi_arr = hi.to_numpy().astype("datetime64[ns]")
        for i in range(len(reqs)):
            j = np.searchsorted(ev_arr, lo_arr[i], side="left")
            if j < len(ev_arr) and ev_arr[j] <= hi_arr[i]:
                flags[i] = 1.0
    reqs["ram_pressure"] = flags
    return reqs


def hypothesis_tests(reqs: pd.DataFrame):
    """Две гипотезы со статистическими тестами."""
    out = {}

    # H1: при давлении на RAM decode tok/s ниже
    a = reqs.loc[reqs["ram_pressure"] == 1, "decode_tps"].dropna()
    b = reqs.loc[reqs["ram_pressure"] == 0, "decode_tps"].dropna()
    u, p = stats.mannwhitneyu(a, b, alternative="less")  # H1: давление -> меньше tok/s
    # Cliff's delta
    n1, n2 = len(a), len(b)
    gt = sum((x > b.to_numpy()[None, :]).sum() for x in a.to_numpy()[:2000])
    lt = sum((x < b.to_numpy()[None, :]).sum() for x in a.to_numpy()[:2000])
    delta = (gt - lt) / (min(n1, n2) * 0 + 2000 * n2)  # нормировка на 2000 сэмплов A
    delta = (gt - lt) / (2000.0 * n2)
    # bootstrap CI разницы медиан
    rng = np.random.default_rng(42)
    diffs = []
    for _ in range(2000):
        diffs.append(np.median(rng.choice(a.to_numpy(), size=n1)) - np.median(rng.choice(b.to_numpy(), size=n2)))
    ci = np.percentile(diffs, [2.5, 97.5])
    out["H1_ram_pressure"] = {
        "hypothesis": "При давлении на RAM (RAM low/critical) decode tok/s статистически значимо ниже, чем в норме",
        "n_pressure": int(n1),
        "n_normal": int(n2),
        "median_tps_pressure": round(float(a.median()), 2),
        "median_tps_normal": round(float(b.median()), 2),
        "mannwhitney_U": float(u),
        "p_value_one_sided": float(p),
        "cliffs_delta": round(float(delta), 4),
        "median_diff_boot95_lo": round(float(ci[0]), 3),
        "median_diff_boot95_hi": round(float(ci[1]), 3),
    }

    # H2: длина генерации влияет на принятие драфтов (короткие всплески vs длинные ответы)
    short = reqs[reqs["generated_tokens"] <= 200]["accept_rate_pct"].dropna()
    long_ = reqs[reqs["generated_tokens"] >= 500]["accept_rate_pct"].dropna()
    u2, p2 = stats.mannwhitneyu(short, long_, alternative="greater")  # короткие -> выше acceptance?
    rng = np.random.default_rng(7)
    d2 = [
        np.median(rng.choice(short.to_numpy(), size=len(short)))
        - np.median(rng.choice(long_.to_numpy(), size=len(long_)))
        for _ in range(2000)
    ]
    ci2 = np.percentile(d2, [2.5, 97.5])
    out["H2_genlen_accept"] = {
        "hypothesis": "Короткие генерации (<=200 ток, tool-call всплески) имеют более высокий acceptance DFlash 2, чем длинные ответы (>=500 ток)",
        "n_short": int(len(short)),
        "n_long": int(len(long_)),
        "median_accept_short_pct": round(float(short.median()), 2),
        "median_accept_long_pct": round(float(long_.median()), 2),
        "mannwhitney_U": float(u2),
        "p_value_one_sided": float(p2),
        "median_diff_boot95_lo": round(float(ci2[0]), 3),
        "median_diff_boot95_hi": round(float(ci2[1]), 3),
    }
    return out


# ------------------------------------------------------------------ сессии

def session_domain_table(sess: pd.DataFrame, calls: pd.DataFrame):
    sess = sess.copy()
    sess["domain"] = sess["session"].map(domain_of)
    return sess


def tool_heatmap(calls: pd.DataFrame):
    mat = calls.pivot_table(index="session", columns="tool", values="is_error", aggfunc="size", fill_value=0)
    err = (
        calls[calls["is_error"]]
        .pivot_table(index="session", columns="tool", values="is_error", aggfunc="size", fill_value=0)
        .reindex(index=mat.index, columns=mat.columns)
        .fillna(0)
    )
    return mat, err


ERROR_PATTERNS = [
    ("edit: не совпал oldText", r"could not find (edits|the exact text)"),
    ("Таймаут/зависание команды", r"timed out after"),
    ("Docker/контейнеры", r"error response from daemon|docker"),
    ("Крэш (segfault/TSan/OOM)", r"segmentation fault|threadsanitizer|core dumped|exited with code 137|exit=137"),
    ("Сборка/компиляция (build/vet/make)", r"go build|go vet|cargo |rustc|make\[|compilation error|syntax error|undefined:|cannot use|unused (import|variable)|not enough arguments|mismatched types|error:|warning: .*\[-W"),
    ("Файл/колонка/модуль не найдены", r"no such file|no such column|no module named|not found|does not exist|enoent"),
    ("Разрешения/доступ/аутентификация", r"permission denied|sudo: a password|operation not permitted|access is denied|eacces|eperm|requires authentication|\"status\": \"401\""),
    ("Исключение в скрипте (python/иное)", r"traceback|operationalerror|keyerror|typeerror|valueerror|attributeerror|indexerror|invalid collation|unterminated"),
    ("Команда вернула ненулевой код", r"exited with code|exit status"),
]


def classify_error(text: str) -> str:
    t = text.lower()
    for label, pat in ERROR_PATTERNS:
        if re.search(pat, t, re.IGNORECASE):
            return label
    return "Прочее"


def error_table(errs: pd.DataFrame):
    errs = errs.copy()
    errs["category"] = errs["text"].map(classify_error)
    return errs


def error_streaks(errs: pd.DataFrame, all_calls: pd.DataFrame):
    """Самые длинные цепочки последовательных ошибок и самые долгие зависания."""
    rows = []
    for sess, g in all_calls.sort_values("ts").groupby("session"):
        streak = 0
        for _, r in g.sort_values("ts").iterrows():
            if r["is_error"]:
                streak += 1
            else:
                if streak >= 3:
                    rows.append({"session": sess, "consecutive_errors": streak})
                streak = 0
        if streak >= 3:
            rows.append({"session": sess, "consecutive_errors": streak})
    streaks = pd.DataFrame(rows, columns=["session", "consecutive_errors"])
    slow = all_calls.sort_values("duration_ms", ascending=False).head(10).reset_index(drop=True)
    return streaks, slow


# ------------------------------------------------------------------ маппинг сессии <-> движок

def map_sessions_to_engine(sess: pd.DataFrame, reqs: pd.DataFrame):
    """Окна сессий (UTC+7) против запросов Basalt; GPU-время и не-GPU разрыв."""
    rows = []
    for _, s in sess.iterrows():
        local_start = s["start_utc"].tz_convert(LOCAL_TZ)
        local_end = s["end_utc"].tz_convert(LOCAL_TZ)
        w = reqs[(reqs["time_local"] >= local_start) & (reqs["time_local"] <= local_end)]
        gpu_s = w["gpu_ms"].sum() / 1000.0 if len(w) else 0.0
        prefill_s = w["prefill_ms"].sum() / 1000.0 if len(w) else 0.0
        wall = s["wall_s"]
        rows.append(
            {
                "session": s["session"],
                "provider": s["provider"],
                "domain": domain_of(s["session"]),
                "local_start": local_start,
                "local_end": local_end,
                "wall_s": wall,
                "requests_in_window": len(w),
                "generated_tokens_window": int(w["generated_tokens"].sum()) if len(w) else 0,
                "gpu_s": gpu_s,
                "prefill_s": prefill_s,
                "decode_s": gpu_s - prefill_s,
                "gpu_share_pct": (gpu_s / wall * 100.0) if wall else float("nan"),
                "prefill_share_of_gpu_pct": (prefill_s / gpu_s * 100.0) if gpu_s else float("nan"),
                "non_gpu_s": wall - gpu_s,
                "non_gpu_share_pct": ((wall - gpu_s) / wall * 100.0) if wall else float("nan"),
            }
        )
    return pd.DataFrame(rows)


def to_jsonable(obj):
    return json.loads(json.dumps(obj, default=lambda o: float(o) if isinstance(o, (np.floating,)) else str(o)))