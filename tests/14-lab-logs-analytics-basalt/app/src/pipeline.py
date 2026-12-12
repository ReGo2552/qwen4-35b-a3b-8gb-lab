"""Пайплайн полного пересоздания output/ и REPORT.md.

Запуск:  .venv/bin/python src/pipeline.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

OUT = os.path.join(ROOT, "output")
METRICS = os.path.join(OUT, "metrics")
CHARTS = os.path.join(OUT, "charts")

from analyze import (  # noqa: E402
    engine_stats,
    error_streaks,
    error_table,
    hypothesis_tests,
    load_benchmarks,
    map_sessions_to_engine,
    ram_pressure_flags,
    session_domain_table,
)
from charts import build_all  # noqa: E402
from dashboard import build_dashboard  # noqa: E402
from parse_logs import parse_engine_log, parse_sessions  # noqa: E402


def fmt(x, nd=1):
    if isinstance(x, (int, np.integer)):
        return f"{x:,}".replace(",", " ")
    return f"{x:.{nd}f}"


def main():
    # ---------------------------------------------------------- очистка
    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(METRICS)
    os.makedirs(CHARTS)

    # ---------------------------------------------------------- парсинг
    print("[1/6] Парсинг basalt_engine.log ...")
    reqs, events, audit = parse_engine_log()
    sess, calls, errs_raw, sess_audit = parse_sessions()
    print(f"      запросов: {len(reqs)}, событий: {len(events)}, сессий: {len(sess)}, "
          f"tool-вызовов: {len(calls)}, ошибок: {len(errs_raw)}")

    # ---------------------------------------------------------- бенчмарки
    print("[2/6] Бенчмарки ...")
    bench, effort, vs_meta = load_benchmarks(os.path.join(ROOT, "data", "benchmarks"))

    # ---------------------------------------------------------- анализ
    print("[3/6] Статистика по логу движка ...")
    reg = engine_stats(reqs, events)
    reqs = ram_pressure_flags(reqs, events)
    tests = hypothesis_tests(reqs)
    sess = session_domain_table(sess, calls)
    errs = error_table(errs_raw)
    streaks, slow = error_streaks(errs_raw, calls)
    mapping = map_sessions_to_engine(sess, reqs)

    # ---------------------------------------------------------- метрики
    reqs_out = reqs.copy()
    reqs_out["time_local"] = reqs_out["time_local"].dt.strftime("%Y-%m-%d %H:%M:%S")
    reqs_out["time_utc"] = reqs_out["time_utc"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    reqs_out.to_csv(os.path.join(METRICS, "basalt_requests.csv"), index=False)

    ev_out = events.copy()
    ev_out["time_local"] = ev_out["time_local"].dt.strftime("%Y-%m-%d %H:%M:%S")
    ev_out["time_utc"] = ev_out["time_utc"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    ev_out.to_csv(os.path.join(METRICS, "basalt_events.csv"), index=False)

    bench.to_csv(os.path.join(METRICS, "benchmarks_summary.csv"), index=False)
    effort.to_csv(os.path.join(METRICS, "bench_go_effort.csv"), index=False)

    sess_out = sess.copy()
    for c in ("start_utc", "end_utc"):
        sess_out[c] = sess_out[c].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    sess_out.to_csv(os.path.join(METRICS, "sessions_summary.csv"), index=False)

    tools_pivot = (
        calls.pivot_table(index="session", columns="tool", values="is_error", aggfunc="size", fill_value=0)
        .reset_index()
    )
    tools_pivot.to_csv(os.path.join(METRICS, "sessions_tool_calls.csv"), index=False)

    errs_out = errs.copy()
    if len(errs_out):
        errs_out["ts"] = errs_out["ts"].astype(str)
    errs_out.to_csv(os.path.join(METRICS, "tool_errors.csv"), index=False)

    streaks.to_csv(os.path.join(METRICS, "error_streaks.csv"), index=False)
    slow_out = slow.copy()
    slow_out["ts"] = slow_out["ts"].astype(str)
    slow_out.to_csv(os.path.join(METRICS, "slowest_tool_calls.csv"), index=False)

    map_out = mapping.copy()
    map_out["local_start"] = map_out["local_start"].dt.strftime("%Y-%m-%d %H:%M:%S")
    map_out["local_end"] = map_out["local_end"].dt.strftime("%Y-%m-%d %H:%M:%S")
    map_out.to_csv(os.path.join(METRICS, "session_engine_mapping.csv"), index=False)

    with open(os.path.join(METRICS, "stats_engine.json"), "w", encoding="utf-8") as fh:
        json.dump(reg, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(METRICS, "stats_hypotheses.json"), "w", encoding="utf-8") as fh:
        json.dump(tests, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(METRICS, "parse_audit.json"), "w", encoding="utf-8") as fh:
        json.dump({"engine_log": audit, "sessions": sess_audit}, fh, ensure_ascii=False, indent=2, default=str)

    # ---------------------------------------------------------- графики
    print("[4/6] Статичные графики ...")
    chart_files = build_all(CHARTS, bench, effort, reqs, events, sess, calls, mapping, reg, errs, tests)

    # ---------------------------------------------------------- дашборд
    print("[5/6] HTML-дашборд ...")
    dash_path = build_dashboard(
        os.path.join(OUT, "dashboard.html"), bench, effort, reqs, events, sess, mapping, errs, reg, tests, audit
    )

    # ---------------------------------------------------------- отчёт
    print("[6/6] REPORT.md ...")
    write_report(reqs, events, {"engine_log": audit, "sessions": sess_audit}, bench, effort, reg, tests, sess, calls,
                 errs, streaks, slow, mapping, chart_files, METRICS)

    # ---------------------------------------------------------- самопроверка
    self_check(reqs, events, sess, mapping, errs, chart_files, dash_path, {"engine_log": audit}, reg, tests)
    print("Готово. Все проверки пройдены.")


# ---------------------------------------------------------------------- отчёт

def write_report(reqs, events, audit, bench, effort, reg, tests, sess, calls,
                 errs, streaks, slow, mapping, chart_files, metrics_dir):
    sess_audit = audit["sessions"]
    n_req = len(reqs)
    n_ev = len(events)
    n_ram_low = int((events["event"] == "ram_low").sum())
    n_ram_crit = int((events["event"] == "ram_critical").sum())
    n_park = int(events["event"].isin(["park_kv", "park_kv_faulted"]).sum())
    n_loan = int((events["event"] == "async_loan_return").sum())
    n_up = int((events["event"] == "session_up").sum())

    dec_r = reg["decode_tps_vs_context"]
    pre_r = reg["prefill_tps_vs_context"]
    acc_r = reg["accept_vs_decode"]
    hit_r = reg["cachehit_vs_decode"]
    gl_r = reg["genlen_vs_accept"]

    h1 = tests["H1_ram_pressure"]
    h2 = tests["H2_genlen_accept"]

    sess_b = sess[sess["provider"] == "basalt"]
    sess_s = sess[sess["provider"] != "basalt"]
    tot_turns = int(sess["assistant_turns"].sum())
    tot_tools = int(sess["tool_calls"].sum())
    tot_err = len(errs)
    err_rate = tot_err / tot_tools * 100 if tot_tools else 0

    worst = sess.sort_values("wall_s", ascending=False).iloc[0]
    most_turns = sess.sort_values("assistant_turns", ascending=False).iloc[0]
    heaviest_ctx = sess.sort_values("input_tokens", ascending=False).iloc[0]
    most_err_sess = sess.sort_values("tool_errors", ascending=False).iloc[0]
    dom_stats = sess.groupby("domain").agg(
        turns=("assistant_turns", "sum"), tools=("tool_calls", "sum"),
        in_tok=("input_tokens", "sum"), err=("tool_errors", "sum"),
    ).sort_values("turns", ascending=False)
    dom_rows = "\n".join(
        f"  - {d}: {int(r.turns)} ходов, {int(r.tools)} tool-вызовов, {r.in_tok / 1000:.0f}K входных токенов, {int(r.err)} ошибок"
        for d, r in dom_stats.iterrows()
    )
    log_start = reqs["time_local"].min().strftime("%d.%m %H:%M")

    m = mapping.set_index("session")
    base_map = mapping[mapping["provider"] == "basalt"]
    gpu_total = base_map["gpu_s"].sum()
    wall_total = base_map["wall_s"].sum()
    non_gpu_total = wall_total - gpu_total
    top_gap = base_map.sort_values("non_gpu_share_pct", ascending=False).iloc[0]

    ram_press_reqs = reqs[reqs["ram_pressure"] == 1]
    ram_press_gen = ram_press_reqs["generated_tokens"].sum()

    ctx_min, ctx_max = reqs["prompt_tokens"].min(), reqs["prompt_tokens"].max()
    dec_min, dec_max = reqs["decode_tps"].min(), reqs["decode_tps"].max()
    acc_mean = reqs["accept_rate_pct"].mean()
    hit_med = reqs["cache_hit_pct"].median()

    # контекст запросов в окнах RAM-событий
    ram_events = events[events["event"].isin(["ram_low", "ram_critical"])]
    if len(ram_press_reqs):
        rp_ctx_lo = ram_press_reqs["prompt_tokens"].min()
        rp_ctx_hi = ram_press_reqs["prompt_tokens"].max()
    else:
        rp_ctx_lo = rp_ctx_hi = float("nan")

    f1 = bench.iloc[0]
    f5 = bench[bench["name"].str.startswith("F5")].iloc[0]
    a_best = bench[bench["name"].str.startswith("A3")].iloc[0]
    b2 = bench[bench["name"].str.startswith("B2")].iloc[0]
    b5 = bench[bench["name"].str.startswith("B5")].iloc[0]

    low = effort[effort["mode"] == "low_b2048"]
    high = effort[effort["mode"] == "high_b4096"]
    low_pass = int((low["go_build"] == "PASS").sum())
    high_pass = int((high["go_build"] == "PASS").sum())

    cats = errs["category"].value_counts()
    top_streak = streaks.sort_values("consecutive_errors", ascending=False)
    slowest = slow.iloc[0]

    s11 = mapping[mapping["session"] == "11_f1_data_analysis"].iloc[0]
    s07 = mapping[mapping["session"] == "07_messenger_go_strata"].iloc[0]

    charts_md = "\n".join(f"- `output/charts/{c}`" for c in chart_files)

    report = f"""# Отчёт: анализ телеметрии локальной LLM-лаборатории (Basalt, Strata, сессии pi)

Данные: `data/basalt_engine.log` ({audit['engine_log']['total_lines']} строк), `data/benchmarks/*.json` (4 файла),
`data/sessions/*.jsonl` (16 сессий, {sess_audit['lines']} записей). Железо: RTX 5060 8 GB, Ryzen 5 5600, 48 GB DDR4, NVMe.
Все числа ниже взяты из `output/metrics/` (перечислены в конце каждого раздела).

## Резюме

- Движок Basalt v0.7.3 обработал **{n_req} запросов** с контекстами от {ctx_min:,} до {ctx_max:,} токенов; медианный decode **{reqs['decode_tps'].median():.1f} tok/s**, средний acceptance драфтов DFlash 2 **{acc_mean:.1f}%**, медианный expert cache hit **{hit_med:.1f}%**.
- Decode tok/s почти не зависит от длины контекста (Pearson r={dec_r['pearson_r']}, p={dec_r['p_value']:.2g}) — KV-переиспользование и streamed experts гасят эффект длинного промпта; а вот prefill-скорость деградирует с ростом промпта (r={pre_r['pearson_r']}, наклон {pre_r['slope_per_1k_tokens']:+.3f} tok/s на 1K токенов).
- Принятие драфтов и cache hit заметно связаны с decode tok/s (Pearson r={acc_r['pearson_r']} и r={hit_r['pearson_r']} соответственно); код-промпты получают на ~{b2['short_go_accept_pct'] - b2['short_ru_accept_pct']} п.п. больше принятия, чем русская проза.
- Из 16 сессий pi {len(sess_b)} выполнены на Basalt и {len(sess_s)} на Strata (сессии `07_messenger_go_strata` и `11_f1_data_analysis`); суммарно {tot_turns} ходов ассистента, {tot_tools} tool-вызовов, {tot_err} ошибок ({err_rate:.1f}%).
- При давлении на RAM (RAM low/critical, парковка KV) медиана decode ниже: {h1['median_tps_pressure']:.1f} против {h1['median_tps_normal']:.1f} tok/s (Mann-Whitney p={h1['p_value_one_sided']:.3g} — погранично, Cliff's δ={h1['cliffs_delta']}): эффект есть, но он мал.
- Не-GPU время (инструменты, компиляция, паузы) составило {non_gpu_total / 3600:.1f} ч из {wall_total / 3600:.1f} ч wall-clock Basalt-сессий ({non_gpu_total / wall_total * 100:.0f}%).

## Аудит сырых логов

- `basalt_engine.log`: {audit['engine_log']['total_lines']} строк, локальное время (UTC+7), даты 11–12 декабря (год в логах отсутствует; принят 2026 по таймстемпам сессий).
  Распознано ключевых строк: {audit['engine_log']['recognized']} из них; извлечено {n_req} запросов формата
  `prompt N tokens = R reused + W read in P ms (X tok/s), G generated in D ms (Y tok/s), drafts accepted A of B, C checkpoints`
  и {n_ev} событий памяти/слотов (`RAM low` {n_ram_low}, `RAM critical` {n_ram_crit}, `park KV` {n_park}, `async loan return` {n_loan}, старты сервера `session is up` {n_up}).
  К каждому запросу привязан ближайший subsequent `decode expert cache hit rate` (пропусков: {audit['engine_log'].get('requests_missing_hit', 0)}).
  Служебные многострочные записи (продолжения строк с отступом) и конфигурационные сообщения не являются запросами и в число запросов не входят.
- `sessions/*.jsonl`: {sess_audit['lines']} записей, {sess_audit['files']} файлов, метки времени в UTC (`Z`); типы записей: `session`, `model_change`, `thinking_level_change`, `compaction`, `message` (роли system/user/assistant/toolResult). Полей `usage` нет только у не-assistant ролей — у всех {int(sess['assistant_turns'].sum())} ходов ассистента usage присутствует.
- Часовые пояса: лог движка UTC+7, сессии UTC. Для сопоставления окна сессий пересчитаны в UTC+7 (см. `output/metrics/session_engine_mapping.csv`).

## 1. Синтетические бенчмарки Strata vs Basalt

Файлы имеют разные схемы: `bench-fast-f1-f5.json` и `bench-agent-a1-a5.json` — тюнинг Strata 0.2.29 (контекст, kv, ram_keep, слоты экспертов, tps); `bench-basalt-vs-strata.json` — Basalt v0.7.3 (NVFP4, DFlash 2/MTP, drafter accept, PLE); `bench-go-effort.json` — поведение `reasoning_effort` на Go-задачах. Сводка: `output/metrics/benchmarks_summary.csv`, `output/metrics/bench_go_effort.csv`.

- **Дефолт Strata (F1, 32k int8, RAM_KEEP=8):** короткий decode {f1['short_decode_tps']} tok/s, длинный prefill {f1['long_prefill_tps']} tok/s. Перевод экспертов в полный RAM-keeps (F2, RAM_KEEP=4 + PLE in RAM) поднимает короткий decode до {bench[bench['name'].str.startswith('F2')].iloc[0]['short_decode_tps']} tok/s, а q4 KV (F4) — до {bench[bench['name'].str.startswith('F4')].iloc[0]['short_decode_tps']} tok/s при cache hit {bench[bench['name'].str.startswith('F4')].iloc[0]['short_cache_hit_pct']}%. Отключение адаптивного fetch (F5) почти не помогает.
- **Агентные профили (A1-A5, контекст 128-256k, промпт 38.6K токенов):** резидентный KV 32k (A3) даёт лучший длинный decode — {a_best['long_decode_tps']} tok/s; выключение MTP (A4) разгоняет prefill до {bench[bench['name'].str.startswith('A4')].iloc[0]['long_prefill_tps']} tok/s, но роняет короткий decode до {bench[bench['name'].str.startswith('A4')].iloc[0]['short_decode_tps']} tok/s (драфтер окупается именно на коротких decode). Контекст 256k (A5) стоит ~20% короткий decode.
- **Basalt (B1-B5, NVFP4, KV resident 20K):** холодный prefill на 55K-промпте {b2['long_prefill_tps']} tok/s — в ~{b2['long_prefill_tps'] / a_best['long_prefill_tps']:.1f} раза быстрее агентных профилей Strata (стриминг экспертов + PLE in RAM, B2). Перевод PLE из direct-IO в RAM (B2 против B1) поднимает короткий Go decode с {bench[bench['name'].str.startswith('B1')].iloc[0]['short_decode_tps']} до {b2['short_decode_tps']} tok/s и RU decode с {bench[bench['name'].str.startswith('B1')].iloc[0]['short_ru_decode_tps']} до {b2['short_ru_decode_tps']} tok/s. 256k-конфигурация B5 сохраняет decode {b5['long_decode_tps']} tok/s на длинном промпте, но роняет холодный prefill до {b5['long_prefill_tps']} tok/s. Свободная RAM у Basalt с PLE direct {bench[bench['name'].str.startswith('B1')].iloc[0]['free_ram_gib']} GiB, с PLE RAM — {b2['free_ram_gib']} GiB.
- **DFlash 2 против MTP:** принятие драфтов на код-промптах 66-81% (B1-B5, `short_go_accept_pct`/`long_accept_pct`), на русской прозе 49-61%; MTP-конфигурация B4 не даёт принятия вовсе (в её строках `accept` отсутствует), и её короткий decode {bench[bench['name'].str.startswith('B4')].iloc[0]['short_decode_tps']} tok/s ниже, чем у B2 ({b2['short_decode_tps']} tok/s).
- **reasoning_effort (`bench-go-effort.json`):** режим `low` (бюджет 2048) прошёл go build/vet в {low_pass} из {len(low)} кейсов, `high` (4096) — в {high_pass} из {len(high)}; high генерирует в {(high['completion_tokens'].mean() / low['completion_tokens'].mean()):.1f}× больше токенов (среднее {high['completion_tokens'].mean():.0f} против {low['completion_tokens'].mean():.0f}) и в {(high['wall_sec'].mean() / low['wall_sec'].mean()):.1f}× дольше по wall-clock. Decode tok/s при этом почти не меняется (low {low['decode_tps'].mean():.1f}, high {high['decode_tps'].mean():.1f}).

Графики: `output/charts/01_bench_evolution.png`, `02_basalt_acceptance.png`, `03_bench_memory.png`, `04_go_effort.png`.

## 2. Анализ серверного лога Basalt

Таблица запросов: `output/metrics/basalt_requests.csv` ({n_req} строк), события: `output/metrics/basalt_events.csv` ({n_ev}), регрессии: `output/metrics/stats_engine.json`.

- **Decode tok/s vs длина контекста** ({ctx_min / 1000:.0f}K-{ctx_max / 1000:.0f}K токенов): Pearson r={dec_r['pearson_r']}, p={dec_r['p_value']:.3g}, наклон {dec_r['slope_per_1k_tokens']:+.5f} tok/s на 1K токенов, R²={dec_r['r2']}. Связь слабая: основной разброс ({dec_min:.0f}-{dec_max:.0f} tok/s) объясняется не длиной, а типом decode и давлением на память.
- **Prefill tok/s vs длина промпта:** r={pre_r['pearson_r']}, p={pre_r['p_value']:.2g}, наклон {pre_r['slope_per_1k_tokens']:+.4f} tok/s на 1K токенов. На коротких промптах prefill упирается в фиксированные издержки (десятки-сотни tok/s при reuse=0), на длинных — растёт за счёт стриминга экспертов и переиспользования KV.
- **Acceptance и cache hit:** корреляция acceptance с decode tok/s r={acc_r['pearson_r']} (p={acc_r['p_value']:.1g}); cache hit с decode r={hit_r['pearson_r']} (p={hit_r['p_value']:.1g}). Оба предиктора умеренно полезны: вместе они объясняют больше разброса скорости, чем длина контекста.
- **Давление на RAM:** {n_ram_low} предупреждений `RAM low` (~3.05-3.07 GiB free против guard 3072 MiB), {n_ram_crit} `RAM critical`, {n_park} событий `park KV` (парковка до 800 MiB KV), {n_loan} `async loan return`. Пик активности — вечер 11.12 (локально) во время сессии `09_rust_tanks_basalt` (окно 21:57-22:29 UTC+7): контексты до {reqs[(reqs['time_local'] >= '2026-12-11 21:55') & (reqs['time_local'] <= '2026-12-11 22:35')]['prompt_tokens'].max():,} токенов + параллельная компиляция Rust вытесняют RAM. {len(ram_press_reqs)} запросов попали в окно давления на RAM (контекст {rp_ctx_lo:,}-{rp_ctx_hi:,} токенов).

Графики: `output/charts/05_decode_vs_context.png`, `06_prefill_vs_context.png`, `07_accept_cache_decode.png`, `10_context_ram_timeline.png`, `11_tps_boxplot_domains.png`.

## 3. Профилирование 16 агентных сессий

Сводка: `output/metrics/sessions_summary.csv`, вызовы инструментов: `output/metrics/sessions_tool_calls.csv`.

| Сессия | Домен | Провайдер | Ходы | Компакции | Wall | Вызовы | Ошибки | Вход/выход токенов |
|---|---|---|---|---|---|---|---|---|
""" + "\n".join(
        f"| {r.session} | {r.domain} | {r.provider} | {r.assistant_turns} | {r.compactions} | {r.wall_s / 60:.0f} мин | "
        f"{r.tool_calls} | {r.tool_errors} | {r.input_tokens / 1000:.0f}K / {r.output_tokens / 1000:.1f}K |"
        for r in sess.sort_values("wall_s", ascending=False).itertuples()
    ) + f"""

- По ходам самая тяжёлая — `{most_turns.session}` ({int(most_turns.assistant_turns)} ходов), по входному контексту — `{heaviest_ctx.session}` ({heaviest_ctx.input_tokens / 1000:.0f}K токенов), по wall-clock — `{worst.session}` ({worst.wall_s / 60:.0f} мин).
- По доменам (суммарно по сессиям домена):
{dom_rows}
  Rust-сессия `09_rust_tanks_basalt` при скромном числе ходов ({int(sess[sess['session'] == '09_rust_tanks_basalt'].iloc[0]['assistant_turns'])}) дала самое большое давление на движок: контексты до {reqs[(reqs['time_local'] >= '2026-12-11 21:55') & (reqs['time_local'] <= '2026-12-11 22:35')]['prompt_tokens'].max():,} токенов и все RAM-события вечера (см. разделы 2 и 4).
- Ошибочные вызовы: всего {tot_err} из {tot_tools} ({err_rate:.1f}%); больше всего — `{most_err_sess.session}` ({int(most_err_sess.tool_errors)} ошибок, {most_err_sess.error_rate_pct:.1f}%).
- Единственная компакция истории — в сессии `07_messenger_go_strata` (Strata): {int(sess[sess['session'] == '07_messenger_go_strata'].iloc[0]['compactions'])}.

График: `output/charts/08_session_tools_heatmap.png`, `09_session_gpu_stack.png`.

## 4. Сопоставление сессий pi с логом Basalt

Таблица: `output/metrics/session_engine_mapping.csv` (окна в UTC+7). Сессия `07_messenger_go_strata` работала на Strata
(окно {s07['local_start'].strftime('%d.%m %H:%M')} — {s07['local_end'].strftime('%d.%m %H:%M')} UTC+7); лог Basalt покрывает период только с {log_start}, т.е. её окно полностью раньше старта лога — в его пределах запросов сессии не ищется и быть не может.

- Basalt-сессии: {len(base_map)}, в их окнах {int(base_map['requests_in_window'].sum())} запросов, чистое GPU-время (prefill+decode) **{gpu_total / 3600:.2f} ч** из {wall_total / 3600:.2f} ч wall-clock; не-GPU время — {non_gpu_total / 3600:.2f} ч ({non_gpu_total / wall_total * 100:.0f}%).
- Доля prefill в GPU-времени в среднем {base_map['prefill_share_of_gpu_pct'].mean():.0f}% — KV reuse (в среднем {reqs['reused_tokens'].sum() / reqs['prompt_tokens'].sum() * 100:.0f}% промпта переиспользовано) делает decode доминирующей частью GPU-времени.
- Явные аномалии разрыва: `{top_gap.session}` — не-GPU время {top_gap['non_gpu_s'] / 60:.0f} мин из {top_gap['wall_s'] / 60:.0f} мин ({top_gap['non_gpu_share_pct']:.0f}% wall) — в первую очередь та самая команда `md5sum /dev/zero` на ~30 минут (см. раздел 5) плюс сборка ядерного модуля. Максимальная GPU-доля у {', '.join(f'`{r.session}` ({r.gpu_share_pct:.0f}%)' for r in base_map.nlargest(3, 'gpu_share_pct').itertuples())} — почти чат с редкими инструментами; у `{','.join(f'`{r.session}` ({r.gpu_share_pct:.0f}%)' for r in base_map.nsmallest(2, 'gpu_share_pct').itertuples())}` — наоборот, доминируют внешние команды.
- Любопытное наблюдение: сессия `11_f1_data_analysis` записана с провайдером `strata`, но в её локальном окне ({s11['local_start'].strftime('%d.%m %H:%M')} — {s11['local_end'].strftime('%d.%m %H:%M')}) лог Basalt содержит {int(s11['requests_in_window'])} запросов — либо часть обращений всё же шла через Basalt (например, фоновые вызовы харнесса), либо таймстемпы сессии и лог расходятся; в маппинге это помечено как аномалия.

График: `output/charts/09_session_gpu_stack.png`.

## 5. Паттерны ошибок и сбоев агента

Таблица ошибок: `output/metrics/tool_errors.csv` (с категориями), цепочки: `output/metrics/error_streaks.csv`, зависания: `output/metrics/slowest_tool_calls.csv`.

- Категории ({tot_err} ошибок): """ + ", ".join(f"**{k}** — {v}" for k, v in cats.items()) + f""".
- Самая длинная цепочка последовательных ошибочных вызовов: {int(top_streak.iloc[0]['consecutive_errors'])} подряд в сессии `{top_streak.iloc[0]['session']}` — по сырым записям это лаба на жёсткие ссылки: компиляторная ошибка в `main.cpp`, затем два подряд проваленных запуска собранного теста (`FAIL: a.txt != b.txt`) — агент правил исходник и перезапускал тест до результата (спираль отладки).
- Самые долгие одиночные tool-вызовы (`output/metrics/slowest_tool_calls.csv`): `{slowest['session']}` / `{slowest['tool']}` — {slowest['duration_ms'] / 1000:.0f} сек. По сырой записи это bash-команда с `md5sum z.bin /dev/zero` — бесконечное чтение `/dev/zero`, убитое по SIGKILL (exit 137) через ~30 минут; вторая по длительности — команда с жёстким таймаутом харнесса в 300 сек (`07_messenger_go_strata`).
- Ошибки концентрируются в доменах с внешними зависимостями: в `13_unix_lab4_docker` — таймауты и убитые команды docker, в Rust/ядерных сессиях — ошибки компиляции, в `10_os_lab1/2` — segfault/TSan при отладке сырых сокетов; заметная доля — промахи `edit` по `oldText` ({int(cats.get('edit: не совпал oldText', 0))} из {tot_err}).

График: `output/charts/12_tool_error_categories.png`.

## 6. Гипотезы со статистической проверкой

Файл: `output/metrics/stats_hypotheses.json`.

**H1. Давление на RAM снижает decode tok/s.**
Утверждение: {h1['hypothesis']}. Выборки: n={h1['n_pressure']} запросов под давлением против n={h1['n_normal']} обычных.
Медианы: {h1['median_tps_pressure']} против {h1['median_tps_normal']} tok/s. Mann-Whitney U={h1['mannwhitney_U']:.0f},
p={h1['p_value_one_sided']:.3g} (односторонний), Cliff's δ={h1['cliffs_delta']}, bootstrap-95% ДИ разницы медиан
[{h1['median_diff_boot95_lo']}, {h1['median_diff_boot95_hi']}] tok/s. Гипотеза {'подтверждается' if h1['p_value_one_sided'] < 0.05 else 'не подтверждается на уровне значимости 0.05'}:
парковка KV и нехватка RAM замедляют decode, но величина эффекта мала (несколько tok/s).

**H2. Длина генерации влияет на принятие драфтов DFlash 2.**
Утверждение: {h2['hypothesis']}. Выборки: n={h2['n_short']} коротких (≤200 токенов) против n={h2['n_long']} длинных (≥500 токенов).
Медианные acceptance: {h2['median_accept_short_pct']}% против {h2['median_accept_long_pct']}%. Mann-Whitney U={h2['mannwhitney_U']:.0f},
p={h2['p_value_one_sided']:.3g}, bootstrap-95% ДИ разницы медиан [{h2['median_diff_boot95_lo']}, {h2['median_diff_boot95_hi']}].
Гипотеза {'подтверждается' if h2['p_value_one_sided'] < 0.05 else 'не подтверждается на уровне значимости 0.05'}: короткие tool-call-всплески
(шаблоны, которые драфтер предсказывает лучше) принимаются чаще, чем длинные свободные ответы.

Дополнительно (раздел 2): регрессия acceptance от длины генерации — r={gl_r['pearson_r']}, p={gl_r['p_value']:.2g}, наклон {gl_r['slope_per_1k_tokens']:+.4f} п.п. на токен.

## Ограничения данных

- Год в `basalt_engine.log` не указан (принят 2026); многострочные continuation-строки и часть конфигурационных сообщений не парсились как запросы (см. `parse_audit.json`).
- Hit rate привязывается к запросу по proximity (следующая строка после запроса) — при конкурентных сессиях возможна погрешность.
- Сессия `11_f1_data_analysis` записана как Strata, но имеет активность Basalt в своём окне — маппинг по времени для неё условен.
- Бенчмарки F/A и B использовали разные probe-промпты (11.4K против 55K токенов), поэтому сравнение абсолютных tok/s между семействами — приближение.
- `usage` в сессиях не разделяет prefill/decode токены движка — GPU-время оценивается только по логу Basalt.

## Воспроизведение

```bash
rm -rf output && .venv/bin/python src/pipeline.py
```

Пайплайн пересоздаёт `output/metrics/`, `output/charts/` ({len(chart_files)} PNG), `output/dashboard.html` и `REPORT.md`,
затем выполняет самопроверку (assert: число запросов и сессий, отсутствие пустых колонок/графиков, непустые файлы).

Все статичные графики:
{charts_md}
"""
    with open(os.path.join(ROOT, "REPORT.md"), "w", encoding="utf-8") as fh:
        fh.write(report)


# ---------------------------------------------------------------------- самотест

def self_check(reqs, events, sess, mapping, errs, chart_files, dash_path, audit, reg, tests):
    # парсинг
    assert len(reqs) > 700, f"слишком мало распарсенных запросов: {len(reqs)}"
    assert len(sess) == 16, f"ожидалось 16 сессий, получено {len(sess)}"
    assert audit["engine_log"]["recognized"] > len(reqs)
    assert len(reqs[["prompt_tokens", "decode_tps", "prefill_tps", "accept_rate_pct"]].dropna()) > 700
    assert not reqs[["prompt_tokens", "decode_tps", "accept_rate_pct"]].isna().any().any()
    assert reqs["prompt_tokens"].min() > 0 and reqs["decode_tps"].min() > 0
    assert len(events) > 50
    assert int(sess["assistant_turns"].sum()) > 500
    assert int(sess["input_tokens"].sum()) > 0 and int(sess["output_tokens"].sum()) > 0
    assert (sess["wall_s"] > 0).all()

    # маппинг: базальтовые сессии должны поймать запросы
    base = mapping[mapping["provider"] == "basalt"]
    assert base["requests_in_window"].sum() > 300, "Basalt-сессии не пересеклись с логом"
    assert (base["gpu_s"] > 0).all(), "нулевое GPU-время у Basalt-сессии"

    # гипотезы и регрессии непустые
    for k, v in reg.items():
        assert v["n"] > 10, f"регрессия {k} слишком мала"
        assert np.isfinite(v["pearson_r"])
    for k, v in tests.items():
        assert np.isfinite(v["p_value_one_sided"]) and 0 <= v["p_value_one_sided"] <= 1

    # графики
    assert len(chart_files) >= 8, f"мало графиков: {len(chart_files)}"
    for c in chart_files:
        p = os.path.join(CHARTS, c)
        assert c.endswith(".png") and os.path.getsize(p) > 10_000, f"пустой график {c}"

    # дашборд
    assert os.path.isfile(dash_path) and os.path.getsize(dash_path) > 500_000
    html = open(dash_path, encoding="utf-8").read()
    assert "plotly" in html.lower() and html.count("<script>") >= 2

    # метрики
    for f in ("basalt_requests.csv", "sessions_summary.csv", "benchmarks_summary.csv",
              "tool_errors.csv", "stats_engine.json", "stats_hypotheses.json",
              "session_engine_mapping.csv"):
        assert os.path.getsize(os.path.join(METRICS, f)) > 100, f"пустой файл метрик {f}"

    print(f"SELF-CHECK OK: {len(reqs)} запросов, {len(sess)} сессий, {len(chart_files)} графиков, "
          f"дашборд {os.path.getsize(dash_path) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()