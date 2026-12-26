"""Test 22: Maximum simultaneous Qwen4 agents on RTX 5060 8 GB VRAM + 48 GB RAM.

Sweeps Basalt 55b688b (clean base qwen4-local, 256K, MTP spec=4, kv=nvfp4,
kv-resident=20480, ple-io=direct, vision=dynamic, temp=0.6, min_p=0.01) across
max-running = 1, 2, 4, 6, 8 slots.

For each slot configuration S:
  1. Startup telemetry: load time, VRAM (nvidia-smi), Windows free RAM, placed
     cuda0/ram GiB, SSD spill experts, KV pool info from Basalt stdout.
  2. Solo (N=1) warm 16K baseline: checks whether configuring S > 1 penalizes
     single-agent speed when only 1 agent is active.
  3. Simultaneous SHORT burst (barrier-synchronized N requests): measures
     aggregate GPU tok/s, per-agent tok/s, wall latency, VRAM hit, and PCIe%.
     On S=1, also runs N=2, 4, 8 queued bursts as the serialized baseline.
  4. Simultaneous WARM 16K multi-agent burst (N distinct agents, each with its
     own ~16K-token corpus and unique needle, warmed into prompt-cache first,
     then firing simultaneously): measures KV prefix reuse, needle accuracy,
     aggregate & per-agent tok/s, preemptions, and RAM/VRAM pressure.
"""

from __future__ import annotations

import concurrent.futures
import ctypes
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import requests

BASALT_ROOT = Path(r"G:\Basalt\basalt-55b688b-windows-x64")
BASALT_EXE = BASALT_ROOT / "bin" / "basalt.exe"
MODEL_PATH = r"G:\models\Qwen4-35B-A3B-Basalt\Qwen4-35B-A3B-NVFP4.basalt"
URL = "http://127.0.0.1:8091"

HERE = Path(__file__).resolve().parent
LAB_ROOT = HERE.parents[1]
LOG_DIR = HERE / "logs"
OUT_JSON = LAB_ROOT / "data" / "bench-test22-max-slots-8gb.json"

SLOT_SWEEP = [1, 2, 4, 6, 8]


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def free_ram_gib() -> float:
    st = MEMORYSTATUSEX()
    st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
    return round(st.ullAvailPhys / (1024 ** 3), 2)


def gpu_vram_mib() -> dict[str, Any]:
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used,memory.free,memory.total,temperature.gpu", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5,
        )
        parts = [p.strip() for p in r.stdout.strip().splitlines()[0].split(",")]
        return {
            "used_mib": int(float(parts[0])),
            "free_mib": int(float(parts[1])),
            "total_mib": int(float(parts[2])),
            "temp_c": round(float(parts[3]), 1),
        }
    except Exception as exc:
        return {"error": str(exc)}


def stop_all_basalt() -> None:
    subprocess.run(["taskkill.exe", "/IM", "basalt.exe", "/T", "/F"], capture_output=True)
    state = BASALT_ROOT / "daily-state.json"
    if state.exists():
        try:
            state.unlink()
        except Exception:
            pass
    for _ in range(20):
        r = subprocess.run(["tasklist.exe", "/FI", "IMAGENAME eq basalt.exe"], capture_output=True, text=True)
        if "basalt.exe" not in r.stdout.lower():
            break
        time.sleep(0.5)
    time.sleep(1.5)


def make_config(slots: int) -> Path:
    prompt_cache = max(8, slots + 2)
    cfg = {
        "version": 2,
        "server": {"host": "127.0.0.1", "port": 8091},
        "models": [
            {
                "alias": "qwen4-local",
                "model": MODEL_PATH,
                "max-running": slots,
                "max-context": 262144,
                "kv": "nvfp4",
                "kv-resident": 20480,
                "ple-io": "direct",
                "pool-workers": 4,
                "ram-reserve-mib": 3072,
                "drafter": "mtp",
                "spec": 4,
                "prompt-cache": prompt_cache,
                "vision": "dynamic",
                "temperature": 0.6,
                "top-p": 0.95,
                "top-k": 20,
                "min-p": 0.01,
            }
        ],
    }
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    p = LOG_DIR / f"cfg-slots-{slots}.json"
    p.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    return p


def start_server(cfg_path: Path, log_path: Path) -> tuple[subprocess.Popen, float, dict[str, Any]]:
    log_f = open(log_path, "wb")
    t0 = time.perf_counter()
    proc = subprocess.Popen(
        [str(BASALT_EXE), "serve", "--config", str(cfg_path)],
        cwd=str(BASALT_ROOT),
        stdout=log_f,
        stderr=subprocess.STDOUT,
    )
    s = requests.Session()
    s.trust_env = False
    health: dict[str, Any] = {}
    deadline = t0 + 180.0
    while time.perf_counter() < deadline:
        if proc.poll() is not None:
            log_f.close()
            tail = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-15:]
            raise RuntimeError(f"basalt exited rc={proc.returncode}: {' | '.join(tail)}")
        try:
            r = s.get(f"{URL}/health", timeout=2)
            if r.status_code == 200:
                health = r.json()
                if health.get("loaded"):
                    load_s = round(time.perf_counter() - t0, 2)
                    props = s.get(f"{URL}/props", timeout=3).json()
                    health["total_slots"] = props.get("total_slots")
                    return proc, load_s, health
        except Exception:
            pass
        time.sleep(0.5)
    proc.kill()
    log_f.close()
    raise RuntimeError("basalt timed out loading (>180s)")


def make_agent_corpus(agent_idx: int, n_blocks: int = 165) -> tuple[str, str, str]:
    """Deterministic ~16K-token corpus unique to agent_idx, with a planted needle."""
    tag = f"AG{agent_idx:02d}"
    needle_mod = 40 + agent_idx * 7
    needle_val = f"{tag}-CHK-{needle_mod * 17 + agent_idx * 31:05d}"
    lines = [f"# Architecture Spec for Service Group {tag}\n"]
    for i in range(n_blocks):
        val = needle_val if i == needle_mod else f"{tag}-VAL-{i * 11 + 5:05d}"
        lines.append(
            f"## Component {tag}_{i:03d}\n"
            f"Owner team {tag}-T{i % 5}, partition={(i * 9 + agent_idx) % 23}, "
            f"retry_ms={40 + (i % 7) * 20}, checksum={val}, "
            f"max_workers={4 + (i % 6)}, pool_cap={16 + (i % 12)}.\n"
        )
    q = (
        f"Look up Component {tag}_{needle_mod:03d} in the spec above. "
        f"First line: state its exact checksum token verbatim. "
        f"Then write a concise 160-200 word Russian engineering checklist for migrating that component safely."
    )
    return "\n".join(lines), q, needle_val


SHORT_TOPICS = [
    "как работает кольцевой буфер в Go и почему размер степени двойки ускоряет индексацию",
    "как работает MVCC в PostgreSQL и зачем нужен процесс VACUUM",
    "как устроен epoll в Linux и чем edge-triggered отличается от level-triggered",
    "как работает copy-on-write при fork() и почему Redis делает RDB-снапшоты без блокировки",
    "как устроен Raft consensus: выборы лидера, термы и репликация журнала",
    "как работает TLS 1.3 handshake за 1-RTT и зачем нужен forward secrecy",
    "как устроен B+Tree индекс в СУБД и почему случайные UUID фрагментируют страницы",
    "как работает планировщик горутин Go (G-M-P модель и work stealing)",
]


def chat_once(
    messages: list[dict[str, str]],
    max_tokens: int = 512,
    reasoning_budget: int = 128,
    barrier: threading.Barrier | None = None,
) -> dict[str, Any]:
    s = requests.Session()
    s.trust_env = False
    body = {
        "model": "qwen4-local",
        "messages": messages,
        "temperature": 0.6,
        "top_p": 0.95,
        "top_k": 20,
        "min_p": 0.01,
        "reasoning_effort": "low",
        "reasoning_budget_tokens": reasoning_budget,
        "max_tokens": max_tokens,
        "stream": False,
    }
    if barrier is not None:
        barrier.wait()
    t0 = time.perf_counter()
    r = s.post(f"{URL}/v1/chat/completions", json=body, timeout=420)
    wall = round(time.perf_counter() - t0, 3)
    if r.status_code != 200:
        return {"ok": False, "status": r.status_code, "error": r.text[:300], "wall_s": wall}
    data = r.json()
    usage = data.get("usage") or {}
    timings = data.get("timings") or {}
    msg = data["choices"][0]["message"]
    return {
        "ok": True,
        "wall_s": wall,
        "prompt_tokens": usage.get("prompt_tokens", 0),
        "cached_tokens": (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0),
        "completion_tokens": usage.get("completion_tokens", 0),
        "reasoning_tokens": (usage.get("completion_tokens_details") or {}).get("reasoning_tokens", 0),
        "prompt_ms": round(float(timings.get("prompt_ms") or 0.0), 1),
        "predicted_ms": round(float(timings.get("predicted_ms") or 0.0), 1),
        "decode_tps": round(float(timings.get("predicted_per_second") or 0.0), 2),
        "finish_reason": data["choices"][0].get("finish_reason"),
        "content": msg.get("content") or "",
    }


def run_parallel_short(n_agents: int) -> dict[str, Any]:
    barrier = threading.Barrier(n_agents)
    msgs_list = [
        [
            {"role": "system", "content": f"Ты технический писатель #{i+1}. Отвечай кратко и по делу на русском языке."},
            {"role": "user", "content": f"Объясни в 180-220 словах, {SHORT_TOPICS[i % len(SHORT_TOPICS)]}. Без кода."},
        ]
        for i in range(n_agents)
    ]
    t0 = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=n_agents) as ex:
        futs = [ex.submit(chat_once, msgs_list[i], 512, 128, barrier) for i in range(n_agents)]
        results = [f.result() for f in futs]
    wall = round(time.perf_counter() - t0, 3)
    ok_res = [r for r in results if r.get("ok")]
    tot_tg = sum(r["completion_tokens"] for r in ok_res)
    per_tps = [r["decode_tps"] for r in ok_res if r.get("decode_tps")]
    per_wall = [r["wall_s"] for r in ok_res]
    return {
        "n_agents": n_agents,
        "ok_count": len(ok_res),
        "wall_s": wall,
        "total_completion_tokens": tot_tg,
        "aggregate_tps": round(tot_tg / wall, 2) if wall > 0 else 0.0,
        "per_agent_tps_min": round(min(per_tps), 2) if per_tps else 0.0,
        "per_agent_tps_avg": round(sum(per_tps) / len(per_tps), 2) if per_tps else 0.0,
        "per_agent_tps_max": round(max(per_tps), 2) if per_tps else 0.0,
        "per_agent_wall_avg": round(sum(per_wall) / len(per_wall), 2) if per_wall else 0.0,
        "per_agent_wall_max": round(max(per_wall), 2) if per_wall else 0.0,
        "vram_after": gpu_vram_mib(),
        "free_ram_gib_after": free_ram_gib(),
        "items": [{k: v for k, v in r.items() if k != "content"} for r in results],
    }


def run_warm_multi_agent(n_agents: int) -> dict[str, Any]:
    """Warm up N independent ~16K agent contexts, then fire all N simultaneously."""
    agents = []
    warmup_rows = []
    for i in range(n_agents):
        corpus, q, needle = make_agent_corpus(i + 1)
        hist = [
            {"role": "system", "content": f"You are Agent {i+1}, a careful systems engineer."},
            {"role": "user", "content": f"Read the specification below and reply 'READY'.\n\n{corpus}"},
        ]
        w = chat_once(hist, max_tokens=64, reasoning_budget=32)
        if w.get("ok"):
            hist.append({"role": "assistant", "content": w["content"]})
        warmup_rows.append({"agent": i + 1, **{k: v for k, v in w.items() if k != "content"}})
        hist.append({"role": "user", "content": q})
        agents.append((i + 1, hist, needle))

    barrier = threading.Barrier(n_agents)
    t0 = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=n_agents) as ex:
        futs = [ex.submit(chat_once, hist, 512, 128, barrier) for _, hist, _ in agents]
        results = [f.result() for f in futs]
    wall = round(time.perf_counter() - t0, 3)

    ok_res = [r for r in results if r.get("ok")]
    needles_ok = 0
    items = []
    for (aid, _, needle), r in zip(agents, results):
        n_ok = bool(r.get("ok") and (needle in (r.get("content") or "")))
        if n_ok:
            needles_ok += 1
        items.append({"agent": aid, "needle": needle, "needle_ok": n_ok, **{k: v for k, v in r.items() if k != "content"}})

    tot_tg = sum(r["completion_tokens"] for r in ok_res)
    per_tps = [r["decode_tps"] for r in ok_res if r.get("decode_tps")]
    cached_pcts = [
        round(100.0 * r["cached_tokens"] / r["prompt_tokens"], 1)
        for r in ok_res if r.get("prompt_tokens", 0) > 0
    ]
    return {
        "n_agents": n_agents,
        "ok_count": len(ok_res),
        "needles_ok": needles_ok,
        "wall_s": wall,
        "total_completion_tokens": tot_tg,
        "aggregate_tps": round(tot_tg / wall, 2) if wall > 0 else 0.0,
        "per_agent_tps_min": round(min(per_tps), 2) if per_tps else 0.0,
        "per_agent_tps_avg": round(sum(per_tps) / len(per_tps), 2) if per_tps else 0.0,
        "per_agent_tps_max": round(max(per_tps), 2) if per_tps else 0.0,
        "cached_pct_avg": round(sum(cached_pcts) / len(cached_pcts), 1) if cached_pcts else 0.0,
        "vram_after": gpu_vram_mib(),
        "free_ram_gib_after": free_ram_gib(),
        "warmup": warmup_rows,
        "items": items,
    }


def parse_log_telemetry(log_path: Path) -> dict[str, Any]:
    txt = log_path.read_text(encoding="utf-8", errors="replace")
    lines = txt.splitlines()
    startup_lines = [
        ln for ln in lines[:45]
        if any(k in ln for k in ("placed", "kv ", "slots", "warning", "loaded", "ram "))
    ]
    preempt_lines = [ln for ln in lines if "preempt" in ln.lower() or "ram low" in ln.lower() or "error:" in ln.lower()]
    hit_vals = [float(m.group(1)) for ln in lines for m in [re.search(r"hit=([\d.]+)%", ln)] if m]
    pcie_vals = [float(m.group(1)) for ln in lines for m in [re.search(r"pcie=([\d.]+)%", ln)] if m]
    ssd_vals = [float(m.group(1)) for ln in lines for m in [re.search(r"ssd=([\d.]+)%", ln)] if m]
    acc_vals = [int(m.group(1)) for ln in lines for m in [re.search(r"acc=(\d+)%", ln)] if m]
    live_tot = [int(m.group(1)) for ln in lines for m in [re.search(r"\|\s*total\s+(\d+)t/s", ln)] if m]
    return {
        "startup_lines": startup_lines,
        "preempt_or_warn_count": len(preempt_lines),
        "preempt_or_warn_sample": preempt_lines[:10],
        "hit_pct_min": min(hit_vals) if hit_vals else None,
        "hit_pct_avg": round(sum(hit_vals) / len(hit_vals), 1) if hit_vals else None,
        "pcie_pct_max": max(pcie_vals) if pcie_vals else None,
        "ssd_pct_max": max(ssd_vals) if ssd_vals else None,
        "acc_pct_avg": round(sum(acc_vals) / len(acc_vals), 1) if acc_vals else None,
        "live_total_tps_peak": max(live_tot) if live_tot else None,
    }


def main() -> None:
    report: dict[str, Any] = {
        "hardware": "RTX 5060 8 GB VRAM, Ryzen 5 5600, 48 GB DDR4, NVMe",
        "engine": "upstream Basalt 55b688b (clean base qwen4-local, 256K, MTP spec=4, kv=nvfp4, kv-resident=20480, ple-io=direct, vision=dynamic, temp=0.6, min_p=0.01)",
        "slot_sweep": SLOT_SWEEP,
        "configs": {},
    }

    def save() -> None:
        OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
        OUT_JSON.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    try:
        for slots in SLOT_SWEEP:
            print(f"\n================ SLOTS = {slots} ================", flush=True)
            stop_all_basalt()
            cfg_path = make_config(slots)
            log_path = LOG_DIR / f"slots-{slots}.log"
            entry: dict[str, Any] = {"slots": slots, "prompt_cache": max(8, slots + 2)}
            try:
                proc, load_s, health = start_server(cfg_path, log_path)
            except Exception as exc:
                entry["load_error"] = str(exc)
                report["configs"][str(slots)] = entry
                save()
                print(f"  [LOAD FAIL] slots={slots}: {exc}", flush=True)
                continue

            try:
                entry["load_s"] = load_s
                entry["health"] = health
                entry["vram_idle"] = gpu_vram_mib()
                entry["free_ram_gib_idle"] = free_ram_gib()
                print(
                    f"  Loaded in {load_s}s | total_slots={health.get('total_slots')} | "
                    f"VRAM={entry['vram_idle'].get('used_mib')} MiB | Free RAM={entry['free_ram_gib_idle']} GiB",
                    flush=True,
                )

                # 1. Solo (N=1) short check
                solo = run_parallel_short(1)
                entry["solo_short"] = solo
                print(f"  [solo N=1] agg={solo['aggregate_tps']} t/s | per={solo['per_agent_tps_avg']} t/s | wall={solo['wall_s']}s", flush=True)

                # 2. Simultaneous SHORT bursts
                short_bursts: dict[str, Any] = {}
                burst_ns = [2, 4, 8] if slots == 1 else [slots]
                if slots == 4:
                    burst_ns = [2, 4]
                for n in burst_ns:
                    b = run_parallel_short(n)
                    short_bursts[str(n)] = b
                    print(
                        f"  [short N={n}] ok={b['ok_count']}/{n} | wall={b['wall_s']}s | "
                        f"agg={b['aggregate_tps']} t/s | per={b['per_agent_tps_min']}-{b['per_agent_tps_max']} (avg {b['per_agent_tps_avg']}) t/s | "
                        f"RAM={b['free_ram_gib_after']} GiB",
                        flush=True,
                    )
                entry["short_bursts"] = short_bursts

                # 3. Simultaneous WARM ~16K multi-agent burst (N=slots, and N=2,4 on slots=1 for comparison)
                warm_bursts: dict[str, Any] = {}
                warm_ns = [2, 4] if slots == 1 else [slots]
                for n in warm_ns:
                    w = run_warm_multi_agent(n)
                    warm_bursts[str(n)] = w
                    print(
                        f"  [warm16K N={n}] ok={w['ok_count']}/{n} needle={w['needles_ok']}/{n} | "
                        f"cached={w['cached_pct_avg']}% | wall={w['wall_s']}s | "
                        f"agg={w['aggregate_tps']} t/s | per={w['per_agent_tps_min']}-{w['per_agent_tps_max']} (avg {w['per_agent_tps_avg']}) t/s | "
                        f"VRAM={w['vram_after'].get('used_mib')} MiB RAM={w['free_ram_gib_after']} GiB",
                        flush=True,
                    )
                entry["warm_bursts"] = warm_bursts
            finally:
                stop_all_basalt()
                entry["log_telemetry"] = parse_log_telemetry(log_path)
                report["configs"][str(slots)] = entry
                save()
                lt = entry["log_telemetry"]
                print(
                    f"  [telemetry] peak_live={lt['live_total_tps_peak']} t/s | hit_avg={lt['hit_pct_avg']}% | "
                    f"pcie_max={lt['pcie_pct_max']}% | ssd_max={lt['ssd_pct_max']}% | warns={lt['preempt_or_warn_count']}",
                    flush=True,
                )
    finally:
        stop_all_basalt()

    print("\n================ FINAL SLOT SCALING SUMMARY ================")
    for s_key, e in report["configs"].items():
        if e.get("load_error"):
            print(f"slots={s_key} | LOAD FAIL: {e['load_error'][:100]}")
            continue
        solo = e["solo_short"]["per_agent_tps_avg"]
        sb = e["short_bursts"].get(s_key) or next(iter(e["short_bursts"].values()))
        wb = e["warm_bursts"].get(s_key) or next(iter(e["warm_bursts"].values()))
        lt = e["log_telemetry"]
        print(
            f"slots={s_key} | load={e['load_s']:4.1f}s | solo={solo:5.1f} t/s | "
            f"short(N={sb['n_agents']}): agg={sb['aggregate_tps']:5.1f} per={sb['per_agent_tps_avg']:5.1f} wall={sb['wall_s']:5.1f}s | "
            f"warm16K(N={wb['n_agents']}): agg={wb['aggregate_tps']:5.1f} per={wb['per_agent_tps_avg']:5.1f} cache={wb['cached_pct_avg']:5.1f}% needle={wb['needles_ok']}/{wb['n_agents']} | "
            f"peak_live={lt['live_total_tps_peak']} hit={lt['hit_pct_avg']}% warn={lt['preempt_or_warn_count']}"
        )


if __name__ == "__main__":
    main()
