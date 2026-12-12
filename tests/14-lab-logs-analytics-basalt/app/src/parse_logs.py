"""Парсинг грязных логов Basalt и JSONL-сессий агента pi.

Всё, что здесь парсится, deterministically извлекается из data/ без захардкоженных чисел.
"""
from __future__ import annotations

import glob
import json
import os
import re
from datetime import datetime, timedelta, timezone

import pandas as pd

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
ENGINE_LOG = os.path.join(DATA_DIR, "basalt_engine.log")
SESSIONS_DIR = os.path.join(DATA_DIR, "sessions")

# Локальное время в basalt_engine.log = UTC+7, год в логах не указан (данные декабрь 2026)
LOCAL_TZ = timezone(timedelta(hours=7))
LOG_YEAR = 2026

TS_RE = re.compile(r"^(\d{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2}) ")

REQ_RE = re.compile(
    r"prompt (?P<total>\d+) tokens = (?P<reused>\d+) reused \+ (?P<read>\d+) read in "
    r"(?P<prefill_ms>\d+) ms \((?P<prefill_tps>[\d.]+) tok/s\), "
    r"(?P<gen>\d+) generated in (?P<decode_ms>\d+) ms \((?P<decode_tps>[\d.]+) tok/s\), "
    r"drafts accepted (?P<acc>\d+) of (?P<drafts>\d+), (?P<checkpoints>\d+) checkpoints"
)
HIT_RE = re.compile(r"decode expert cache hit rate: ([\d.]+)% \((\d+) hits / (\d+) lookups\)")
RAM_LOW_RE = re.compile(r"warning: RAM low: (\d+) MiB free < (\d+) MiB guard")
RAM_CRIT_RE = re.compile(r"warning: RAM critical: ([\d.]+) MiB free, below the (\d+) MiB guard for (\d+) s")
PARK_RE = re.compile(r"park KV: pool (\d+) segments, (\d+) MiB")
PARK_FAULT_RE = re.compile(r"park KV: (\d+) MiB faulted ahead")
LOAN_RE = re.compile(r"async loan return: (\d+) slots, batch (\d+)")
UP_RE = re.compile(r"session is up \(engine ([\d.]+)\)")


def _parse_ts(line: str):
    m = TS_RE.match(line)
    if not m:
        return None, None
    mo, d, hh, mm, ss = (int(x) for x in m.groups())
    local = datetime(LOG_YEAR, mo, d, hh, mm, ss, tzinfo=LOCAL_TZ)
    return local, local.astimezone(timezone.utc)


def parse_engine_log(path: str = ENGINE_LOG):
    """Возвращает (requests_df, events_df, unparsed_counter).

    requests_df — по одному запросу; к каждому запросу привязан ближайший
    subsequent "decode expert cache hit rate" (до следующего запроса).
    """
    rows, events = [], []
    unparsed = {"total_lines": 0, "recognized": 0}
    pending_hit = None  # последний увиденный hit-rate (привязывается к след. запросу)
    last_req_time = None

    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.rstrip("\n")
            unparsed["total_lines"] += 1
            ts_local, ts_utc = _parse_ts(line)
            if ts_local is None:
                continue

            m = REQ_RE.search(line)
            if m:
                g = m.groupdict()
                rows.append(
                    {
                        "time_local": ts_local,
                        "time_utc": ts_utc,
                        "prompt_tokens": int(g["total"]),
                        "reused_tokens": int(g["reused"]),
                        "read_tokens": int(g["read"]),
                        "prefill_ms": int(g["prefill_ms"]),
                        "prefill_tps": float(g["prefill_tps"]),
                        "generated_tokens": int(g["gen"]),
                        "decode_ms": int(g["decode_ms"]),
                        "decode_tps": float(g["decode_tps"]),
                        "drafts_accepted": int(g["acc"]),
                        "drafts_total": int(g["drafts"]),
                        "checkpoints": int(g["checkpoints"]),
                    }
                )
                unparsed["recognized"] += 1
                if pending_hit is not None and last_req_time is not None:
                    rows[-1].update(pending_hit)
                    pending_hit = None
                last_req_time = ts_local
                continue

            m = HIT_RE.search(line)
            if m:
                pending_hit = {
                    "cache_hit_pct": float(m.group(1)),
                    "cache_hits": int(m.group(2)),
                    "cache_lookups": int(m.group(3)),
                }
                unparsed["recognized"] += 1
                continue

            m = RAM_LOW_RE.search(line)
            if m:
                events.append({"time_local": ts_local, "time_utc": ts_utc, "event": "ram_low",
                               "free_mib": int(m.group(1)), "guard_mib": int(m.group(2))})
                unparsed["recognized"] += 1
                continue
            m = RAM_CRIT_RE.search(line)
            if m:
                events.append({"time_local": ts_local, "time_utc": ts_utc, "event": "ram_critical",
                               "free_mib": float(m.group(1)), "guard_mib": int(m.group(2)),
                               "duration_s": int(m.group(3))})
                unparsed["recognized"] += 1
                continue
            m = PARK_FAULT_RE.search(line)
            if m:
                events.append({"time_local": ts_local, "time_utc": ts_utc, "event": "park_kv_faulted",
                               "mib": int(m.group(1))})
                unparsed["recognized"] += 1
                continue
            m = PARK_RE.search(line)
            if m:
                events.append({"time_local": ts_local, "time_utc": ts_utc, "event": "park_kv",
                               "segments": int(m.group(1)), "mib": int(m.group(2))})
                unparsed["recognized"] += 1
                continue
            m = LOAN_RE.search(line)
            if m:
                events.append({"time_local": ts_local, "time_utc": ts_utc, "event": "async_loan_return",
                               "slots": int(m.group(1)), "batch": int(m.group(2))})
                unparsed["recognized"] += 1
                continue
            m = UP_RE.search(line)
            if m:
                events.append({"time_local": ts_local, "time_utc": ts_utc, "event": "session_up",
                               "engine": m.group(1)})
                unparsed["recognized"] += 1
                continue

    df = pd.DataFrame(rows)
    df["accept_rate_pct"] = df["drafts_accepted"] / df["drafts_total"] * 100.0
    df["gpu_ms"] = df["prefill_ms"] + df["decode_ms"]
    ev = pd.DataFrame(events)
    unparsed["requests_parsed"] = len(df)
    unparsed["requests_missing_hit"] = int(df["cache_hit_pct"].isna().sum()) if "cache_hit_pct" in df else len(df)
    return df, ev, unparsed


# ---------------------------------------------------------------- sessions

TOOL_ARG_HINTS = {
    "bash": lambda a: str(a.get("command", ""))[:160],
    "read": lambda a: str(a.get("path", "")),
    "write": lambda a: str(a.get("path", "")),
    "edit": lambda a: str(a.get("path", "")),
}


def _result_text(msg: dict) -> str:
    parts = []
    for c in msg.get("content", []) or []:
        if isinstance(c, dict) and c.get("type") == "text":
            parts.append(str(c.get("text", "")))
    return "\n".join(parts)


def parse_sessions(dirpath: str = SESSIONS_DIR):
    """Возвращает (sessions_df, tool_calls_df, tool_errors_df, audit)."""
    sess_rows, call_rows, err_rows = [], [], []
    audit = {"files": 0, "lines": 0}

    for path in sorted(glob.glob(os.path.join(dirpath, "*.jsonl"))):
        audit["files"] += 1
        name = os.path.splitext(os.path.basename(path))[0]
        provider = model = None
        compactions = 0
        user_msgs = 0
        asst_msgs = 0
        in_tok = out_tok = cache_read = 0
        t_first = t_last = None
        tool_by_id = {}

        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                audit["lines"] += 1
                try:
                    d = json.loads(line)
                except json.JSONDecodeError:
                    continue
                ts = d.get("timestamp")
                if ts:
                    try:
                        t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                    except ValueError:
                        t = None
                    if t is not None:
                        if t_first is None or t < t_first:
                            t_first = t
                        if t_last is None or t > t_last:
                            t_last = t
                typ = d.get("type")
                if typ == "model_change":
                    provider, model = d.get("provider"), d.get("modelId")
                elif typ == "compaction":
                    compactions += 1
                elif typ != "message":
                    continue
                msg = d.get("message") or {}
                role = msg.get("role")
                if role == "user":
                    user_msgs += 1
                elif role == "assistant":
                    asst_msgs += 1
                    u = msg.get("usage") or {}
                    in_tok += int(u.get("input", 0) or 0)
                    out_tok += int(u.get("output", 0) or 0)
                    cache_read += int(u.get("cacheRead", 0) or 0)
                    for c in msg.get("content", []) or []:
                        if isinstance(c, dict) and c.get("type") == "toolCall":
                            tool_by_id[c.get("id")] = {
                                "name": c.get("name"),
                                "args": c.get("arguments") or {},
                                "ts": ts,
                                "call_id": c.get("id"),
                            }
                elif role == "toolResult":
                    call_id = msg.get("toolCallId")
                    call = tool_by_id.get(call_id, {})
                    tool_name = msg.get("toolName") or call.get("name") or "?"
                    is_err = bool(msg.get("isError"))
                    text = _result_text(msg)
                    call_rows.append(
                        {
                            "session": name,
                            "tool": tool_name,
                            "is_error": is_err,
                            "duration_ms": int(msg.get("durationMs", 0) or 0),
                            "ts": ts,
                        }
                    )
                    if is_err:
                        err_rows.append(
                            {
                                "session": name,
                                "tool": tool_name,
                                "ts": ts,
                                "duration_ms": int(msg.get("durationMs", 0) or 0),
                                "arg_hint": TOOL_ARG_HINTS.get(tool_name, lambda a: "")(call.get("args", {})),
                                "text": text,
                            }
                        )

        wall_s = (t_last - t_first).total_seconds() if t_first and t_last else float("nan")
        sess_rows.append(
            {
                "session": name,
                "provider": provider,
                "model": model,
                "start_utc": t_first,
                "end_utc": t_last,
                "wall_s": wall_s,
                "assistant_turns": asst_msgs,
                "user_msgs": user_msgs,
                "compactions": compactions,
                "tool_calls": sum(1 for r in call_rows if r["session"] == name),
                "tool_errors": sum(1 for r in call_rows if r["session"] == name and r["is_error"]),
                "input_tokens": in_tok,
                "output_tokens": out_tok,
                "cache_read_tokens": cache_read,
            }
        )

    sess = pd.DataFrame(sess_rows)
    sess["error_rate_pct"] = sess["tool_errors"] / sess["tool_calls"] * 100.0
    calls = pd.DataFrame(call_rows)
    errs = pd.DataFrame(err_rows)
    audit["tool_calls_total"] = len(calls)
    audit["tool_errors_total"] = len(errs)
    return sess, calls, errs, audit


DOMAIN_MAP = {
    "07_messenger_go_strata": "Go P2P (Strata)",
    "09_rust_tanks_basalt": "Rust TUI",
    "10_os_lab1": "ОС/UNIX userland",
    "10_os_lab2": "ОС/UNIX userland",
    "10_unix_lab1": "ОС/UNIX userland",
    "10_unix_lab2": "ОС/UNIX userland",
    "10_unix_lab3": "ОС/UNIX userland",
    "11_f1_data_analysis": "F1 аналитика",
    "12_iad_lab1_eda": "ML/Jupyter (ИАД)",
    "12_iad_lab2_prep": "ML/Jupyter (ИАД)",
    "12_iad_lab3_cluster": "ML/Jupyter (ИАД)",
    "12_iad_lab4_classif": "ML/Jupyter (ИАД)",
    "13_os_lab3_proc": "Ядро Linux + Docker",
    "13_os_lab4_wq": "Ядро Linux + Docker",
    "13_unix_lab4_docker": "Ядро Linux + Docker",
    "13_unix_lab5_zero": "Ядро Linux + Docker",
}


def domain_of(session: str) -> str:
    return DOMAIN_MAP.get(session, "Прочее")