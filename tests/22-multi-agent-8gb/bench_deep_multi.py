"""Test 22B/C/D: Deep multi-agent stress tests on RTX 5060 8 GB + 48 GB RAM.

Covers:
  - 22B: Heavy context simultaneous bursts on max-running=4 (and 2):
      * 4 x ~32K = ~128K concurrent KV tokens
      * 4 x ~48K = ~192K concurrent KV tokens (extreme stress / preemption probe)
      * 2 x ~64K = ~128K heavy brownfield pair (on slots=4)
  - 22C: Simultaneous Vision (PNG) + Text on max-running=4:
      * 2 Vision agents (real F1 PNGs) + 2 Text agents firing at the exact same instant
      * 4 Vision agents firing 4 PNGs simultaneously!
  - 22D: Mixed Base (qwen4-local) + OpenUncensored LoRA (qwen4-open) on max-running=4:
      * 2 Base + 2 LoRA firing simultaneously (verifying Basalt's alternating-batch note)
      * 4 LoRA firing simultaneously
"""

from __future__ import annotations

import base64
import concurrent.futures
import ctypes
import json
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

import requests

BASALT_ROOT = Path(r"G:\Basalt\basalt-55b688b-windows-x64")
BASALT_EXE = BASALT_ROOT / "bin" / "basalt.exe"
MODEL_PATH = r"G:\models\Qwen4-35B-A3B-Basalt\Qwen4-35B-A3B-NVFP4.basalt"
LORA_PATH = r"G:\models\Qwen4-35B-A3B-Basalt\adapters\OpenUncensored\adapter_model.safetensors"
URL = "http://127.0.0.1:8091"

HERE = Path(__file__).resolve().parent
LAB_ROOT = HERE.parents[1]
LOG_DIR = HERE / "logs"
CHARTS_DIR = LAB_ROOT / "tests" / "21-f1-vision-rematch" / "charts"
OUT_JSON = LAB_ROOT / "data" / "bench-test22b-deep-multi-agent.json"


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
    for _ in range(20):
        r = subprocess.run(["tasklist.exe", "/FI", "IMAGENAME eq basalt.exe"], capture_output=True, text=True)
        if "basalt.exe" not in r.stdout.lower():
            break
        time.sleep(0.5)
    time.sleep(1.5)


def make_config(name: str, slots: int, with_lora: bool = False) -> Path:
    models: list[dict[str, Any]] = [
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
            "prompt-cache": 8,
            "vision": "dynamic",
            "temperature": 0.6,
            "top-p": 0.95,
            "top-k": 20,
            "min-p": 0.01,
        }
    ]
    if with_lora:
        models.append(
            {
                "alias": "qwen4-open",
                "base": "qwen4-local",
                "adapter": LORA_PATH,
                "temperature": 0.6,
                "top-p": 0.95,
                "top-k": 20,
                "min-p": 0.01,
            }
        )
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    p = LOG_DIR / f"cfg-{name}.json"
    p.write_text(json.dumps({"version": 2, "server": {"host": "127.0.0.1", "port": 8091}, "models": models}, indent=2) + "\n", encoding="utf-8")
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
    deadline = t0 + 180.0
    while time.perf_counter() < deadline:
        if proc.poll() is not None:
            log_f.close()
            tail = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-15:]
            raise RuntimeError(f"basalt exited rc={proc.returncode}: {' | '.join(tail)}")
        try:
            r = s.get(f"{URL}/health", timeout=2)
            if r.status_code == 200 and r.json().get("loaded"):
                load_s = round(time.perf_counter() - t0, 2)
                props = s.get(f"{URL}/props", timeout=3).json()
                h = r.json()
                h["total_slots"] = props.get("total_slots")
                return proc, load_s, h
        except Exception:
            pass
        time.sleep(0.5)
    proc.kill()
    log_f.close()
    raise RuntimeError("basalt load timeout")


def parse_log_telemetry(log_path: Path, since_line: int = 0) -> tuple[dict[str, Any], int]:
    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    sub = lines[since_line:]
    preempts = [ln for ln in sub if any(k in ln.lower() for k in ("preempt", "ram low", "ram critical", "error:"))]
    hit_vals = [float(m.group(1)) for ln in sub for m in [re.search(r"hit=([\d.]+)%", ln)] if m]
    pcie_vals = [float(m.group(1)) for ln in sub for m in [re.search(r"pcie=([\d.]+)%", ln)] if m]
    ssd_vals = [float(m.group(1)) for ln in sub for m in [re.search(r"ssd=([\d.]+)%", ln)] if m]
    live_tot = [int(m.group(1)) for ln in sub for m in [re.search(r"\|\s*total\s+(\d+)t/s", ln)] if m]
    media_ms = [float(m.group(1)) for ln in sub for m in [re.search(r"media_ms=([\d.]+)", ln)] if m]
    return {
        "preempt_or_err_count": len(preempts),
        "preempt_or_err_sample": preempts[:8],
        "hit_pct_avg": round(sum(hit_vals) / len(hit_vals), 1) if hit_vals else None,
        "hit_pct_min": min(hit_vals) if hit_vals else None,
        "pcie_pct_max": max(pcie_vals) if pcie_vals else None,
        "ssd_pct_max": max(ssd_vals) if ssd_vals else None,
        "live_total_tps_peak": max(live_tot) if live_tot else None,
        "media_ms": media_ms,
    }, len(lines)


def make_heavy_corpus(agent_idx: int, target_k: int) -> tuple[str, str, str]:
    """Generate ~target_k tokens (~56 tokens/block => ~18 blocks per 1K tokens)."""
    n_blocks = int(target_k * 18)
    tag = f"H{target_k}A{agent_idx}"
    needle_mod = n_blocks // 3 + agent_idx * 13
    needle_val = f"{tag}-KEY-{needle_mod * 19 + agent_idx * 41:06d}"
    lines = [f"# Deep Technical Specification {tag}\n"]
    for i in range(n_blocks):
        val = needle_val if i == needle_mod else f"{tag}-DAT-{i * 7 + 3:06d}"
        lines.append(
            f"## Service {tag}_{i:04d}\n"
            f"Region eu-west-{(i % 3) + 1}, shard={(i * 11 + agent_idx) % 64}, "
            f"timeout_ms={100 + (i % 8) * 50}, token={val}, "
            f"concurrency={4 + (i % 12)}, mem_mb={256 + (i % 5) * 128}.\n"
        )
    q = (
        f"Find Service {tag}_{needle_mod:04d} in the specification above. "
        f"Start your answer with its exact token verbatim on line 1, then write 120-160 words in Russian explaining how to roll out a schema update for it safely."
    )
    return "\n".join(lines), q, needle_val


def chat_req(
    model: str,
    messages: list[dict[str, Any]],
    max_tokens: int = 640,
    reasoning_budget: int = 256,
    barrier: threading.Barrier | None = None,
) -> dict[str, Any]:
    s = requests.Session()
    s.trust_env = False
    body = {
        "model": model,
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
    r = s.post(f"{URL}/v1/chat/completions", json=body, timeout=600)
    wall = round(time.perf_counter() - t0, 3)
    if r.status_code != 200:
        return {"ok": False, "model": model, "status": r.status_code, "error": r.text[:300], "wall_s": wall}
    data = r.json()
    usage = data.get("usage") or {}
    timings = data.get("timings") or {}
    msg = data["choices"][0]["message"]
    return {
        "ok": True,
        "model": model,
        "wall_s": wall,
        "prompt_tokens": usage.get("prompt_tokens", 0),
        "cached_tokens": (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0),
        "completion_tokens": usage.get("completion_tokens", 0),
        "reasoning_tokens": (usage.get("completion_tokens_details") or {}).get("reasoning_tokens", 0),
        "prompt_ms": round(float(timings.get("prompt_ms") or 0.0), 1),
        "decode_tps": round(float(timings.get("predicted_per_second") or 0.0), 2),
        "finish_reason": data["choices"][0].get("finish_reason"),
        "content": msg.get("content") or "",
    }


def run_heavy_scenario(log_path: Path, n_agents: int, target_k: int) -> dict[str, Any]:
    print(f"\n--- 22B Heavy: {n_agents} x ~{target_k}K (target total ~{n_agents*target_k}K KV) ---", flush=True)
    _, line0 = parse_log_telemetry(log_path, 0)
    agents = []
    warmups = []
    for i in range(n_agents):
        corpus, q, needle = make_heavy_corpus(i + 1, target_k)
        hist = [
            {"role": "system", "content": f"You are Agent {i+1}. Follow instructions strictly."},
            {"role": "user", "content": f"Ingest this specification and reply OK.\n\n{corpus}"},
        ]
        w = chat_req("qwen4-local", hist, max_tokens=64, reasoning_budget=32)
        if w.get("ok"):
            hist.append({"role": "assistant", "content": w["content"]})
        warmups.append({"agent": i + 1, **{k: v for k, v in w.items() if k != "content"}})
        print(
            f"  warmup A{i+1}: ok={w.get('ok')} pp={w.get('prompt_tokens')} pp_ms={w.get('prompt_ms')} "
            f"wall={w.get('wall_s')}s RAM={free_ram_gib()} GiB",
            flush=True,
        )
        hist.append({"role": "user", "content": q})
        agents.append((i + 1, hist, needle))

    _, line_burst = parse_log_telemetry(log_path, 0)
    barrier = threading.Barrier(n_agents)
    t0 = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=n_agents) as ex:
        futs = [ex.submit(chat_req, "qwen4-local", hist, 640, 256, barrier) for _, hist, _ in agents]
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

    tot_pp = sum(r["prompt_tokens"] for r in ok_res)
    tot_cached = sum(r["cached_tokens"] for r in ok_res)
    tot_tg = sum(r["completion_tokens"] for r in ok_res)
    per_tps = [r["decode_tps"] for r in ok_res if r.get("decode_tps")]
    tel, _ = parse_log_telemetry(log_path, line_burst)

    res = {
        "n_agents": n_agents,
        "target_k_per_agent": target_k,
        "actual_total_prompt_tokens": tot_pp,
        "actual_total_cached_tokens": tot_cached,
        "cached_pct": round(100.0 * tot_cached / tot_pp, 1) if tot_pp else 0.0,
        "ok_count": len(ok_res),
        "needles_ok": needles_ok,
        "wall_s": wall,
        "total_completion_tokens": tot_tg,
        "aggregate_tps": round(tot_tg / wall, 2) if wall > 0 else 0.0,
        "per_agent_tps_min": round(min(per_tps), 2) if per_tps else 0.0,
        "per_agent_tps_avg": round(sum(per_tps) / len(per_tps), 2) if per_tps else 0.0,
        "per_agent_tps_max": round(max(per_tps), 2) if per_tps else 0.0,
        "vram_after": gpu_vram_mib(),
        "free_ram_gib_after": free_ram_gib(),
        "burst_telemetry": tel,
        "warmups": warmups,
        "items": items,
    }
    print(
        f"  [BURST {n_agents}x{target_k}K] total_pp={tot_pp:,} cached={res['cached_pct']}% ok={len(ok_res)}/{n_agents} "
        f"needle={needles_ok}/{n_agents} wall={wall}s agg={res['aggregate_tps']} t/s per={res['per_agent_tps_avg']} t/s "
        f"VRAM={res['vram_after'].get('used_mib')} MiB RAM={res['free_ram_gib_after']} GiB "
        f"hit={tel['hit_pct_avg']}% ssd={tel['ssd_pct_max']}% preempt/err={tel['preempt_or_err_count']}",
        flush=True,
    )
    return res


def img_messages(path: Path, prompt: str) -> list[dict[str, Any]]:
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return [
        {
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                {"type": "text", "text": prompt},
            ],
        }
    ]


def run_vision_multi(log_path: Path) -> dict[str, Any]:
    print("\n--- 22C Simultaneous Vision + Text (slots=4) ---", flush=True)
    p1 = CHARTS_DIR / "chart_04_h2h_dumbbell.png"
    p2 = CHARTS_DIR / "chart_06_era_normalization.png"
    p3 = CHARTS_DIR / "chart_02_dnf_structure.png"
    p4 = CHARTS_DIR / "chart_12_team_move.png"

    # Case 1: 2 Vision + 2 Text simultaneously
    _, line0 = parse_log_telemetry(log_path, 0)
    jobs_mix = [
        ("vis_chart04", img_messages(p1, "Кто первый сверху на этом графике и какое у него значение дельты? Ответь коротко, затем опиши график в 3 предложениях."), "Jim Clark"),
        ("vis_chart06", img_messages(p2, "Кто занимает 1-е место по очкам слева и 1-е место по win-rate справа? Ответь коротко, затем опиши график в 3 предложениях."), "Verstappen"),
        ("txt_1", [{"role": "user", "content": "Объясни в 160-200 словах на русском, как работает work stealing в планировщике Go."}], ""),
        ("txt_2", [{"role": "user", "content": "Объясни в 160-200 словах на русском, как работает WAL (Write-Ahead Logging) в PostgreSQL."}], ""),
    ]
    bar = threading.Barrier(len(jobs_mix))
    t0 = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(chat_req, "qwen4-local", msgs, 512, 192, bar) for _, msgs, _ in jobs_mix]
        outs = [f.result() for f in futs]
    wall_mix = round(time.perf_counter() - t0, 3)
    tel_mix, line1 = parse_log_telemetry(log_path, line0)
    mix_items = []
    for (name, _, expect), r in zip(jobs_mix, outs):
        acc_ok = True if not expect else (expect.lower() in (r.get("content") or "").lower())
        mix_items.append({"job": name, "expect": expect, "acc_ok": acc_ok, **{k: v for k, v in r.items() if k != "content"}})
    tot_tg_mix = sum(r["completion_tokens"] for r in outs if r.get("ok"))
    print(
        f"  [2 Vis + 2 Txt] ok={sum(1 for r in outs if r.get('ok'))}/4 acc={sum(1 for x in mix_items if x['acc_ok'])}/4 "
        f"wall={wall_mix}s agg={round(tot_tg_mix/wall_mix,1)} t/s media_ms={tel_mix['media_ms']} warns={tel_mix['preempt_or_err_count']}",
        flush=True,
    )

    # Case 2: 4 Vision PNGs simultaneously!
    jobs_4v = [
        ("vis1_c04", img_messages(p1, "Назови имя первого пилота сверху и его число, затем 2 предложения вывода."), "Jim Clark"),
        ("vis2_c06", img_messages(p2, "Назови имя пилота на 1-м месте слева (по очкам), затем 2 предложения вывода."), "Hamilton"),
        ("vis3_c02", img_messages(p3, "Какая причина сходов (механика или аварии) доминирует синим цветом в 1950-1960-х? 2 предложения."), "механ"),
        ("vis4_c12", img_messages(p4, "Какой наклон линии регрессии указан в легенде слева внизу и какой R^2 в заголовке? 2 предложения."), "0.44"),
    ]
    bar4 = threading.Barrier(4)
    t0 = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(chat_req, "qwen4-local", msgs, 384, 160, bar4) for _, msgs, _ in jobs_4v]
        outs4 = [f.result() for f in futs]
    wall_4v = round(time.perf_counter() - t0, 3)
    tel_4v, _ = parse_log_telemetry(log_path, line1)
    v4_items = []
    for (name, _, expect), r in zip(jobs_4v, outs4):
        acc_ok = expect.lower() in (r.get("content") or "").lower()
        v4_items.append({"job": name, "expect": expect, "acc_ok": acc_ok, **{k: v for k, v in r.items() if k != "content"}})
    tot_tg_4v = sum(r["completion_tokens"] for r in outs4 if r.get("ok"))
    print(
        f"  [4 Vis simul ] ok={sum(1 for r in outs4 if r.get('ok'))}/4 acc={sum(1 for x in v4_items if x['acc_ok'])}/4 "
        f"wall={wall_4v}s agg={round(tot_tg_4v/wall_4v,1)} t/s media_ms={tel_4v['media_ms']} warns={tel_4v['preempt_or_err_count']}",
        flush=True,
    )
    return {
        "mix_2vis_2txt": {
            "wall_s": wall_mix,
            "aggregate_tps": round(tot_tg_mix / wall_mix, 2) if wall_mix else 0.0,
            "telemetry": tel_mix,
            "vram_after": gpu_vram_mib(),
            "free_ram_gib_after": free_ram_gib(),
            "items": mix_items,
        },
        "simul_4vis": {
            "wall_s": wall_4v,
            "aggregate_tps": round(tot_tg_4v / wall_4v, 2) if wall_4v else 0.0,
            "telemetry": tel_4v,
            "vram_after": gpu_vram_mib(),
            "free_ram_gib_after": free_ram_gib(),
            "items": v4_items,
        },
    }


def run_mixed_lora_multi(log_path: Path) -> dict[str, Any]:
    print("\n--- 22D Mixed Base + OpenUncensored LoRA (slots=4) ---", flush=True)
    prompts = [
        "Объясни в 180-220 словах на русском, как работает B+Tree в СУБД.",
        "Объясни в 180-220 словах на русском, как работает TLS 1.3 handshake.",
        "Объясни в 180-220 словах на русском, как устроен Raft consensus.",
        "Объясни в 180-220 словах на русском, как работает epoll в Linux.",
    ]

    out: dict[str, Any] = {}
    for label, models in [
        ("4x_base", ["qwen4-local"] * 4),
        ("4x_lora", ["qwen4-open"] * 4),
        ("2x_base_2x_lora", ["qwen4-local", "qwen4-open", "qwen4-local", "qwen4-open"]),
    ]:
        _, l0 = parse_log_telemetry(log_path, 0)
        bar = threading.Barrier(4)
        t0 = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
            futs = [
                ex.submit(chat_req, models[i], [{"role": "user", "content": prompts[i]}], 512, 128, bar)
                for i in range(4)
            ]
            res = [f.result() for f in futs]
        wall = round(time.perf_counter() - t0, 3)
        tel, _ = parse_log_telemetry(log_path, l0)
        ok_res = [r for r in res if r.get("ok")]
        tot_tg = sum(r["completion_tokens"] for r in ok_res)
        per_tps = [r["decode_tps"] for r in ok_res if r.get("decode_tps")]
        out[label] = {
            "wall_s": wall,
            "ok_count": len(ok_res),
            "total_completion_tokens": tot_tg,
            "aggregate_tps": round(tot_tg / wall, 2) if wall else 0.0,
            "per_agent_tps_avg": round(sum(per_tps) / len(per_tps), 2) if per_tps else 0.0,
            "telemetry": tel,
            "items": [{k: v for k, v in r.items() if k != "content"} for r in res],
        }
        print(
            f"  [{label:16s}] ok={len(ok_res)}/4 wall={wall}s agg={out[label]['aggregate_tps']} t/s "
            f"per={out[label]['per_agent_tps_avg']} t/s hit={tel['hit_pct_avg']}% warns={tel['preempt_or_err_count']}",
            flush=True,
        )
    return out


def main() -> None:
    report: dict[str, Any] = {"tests": {}}

    def save() -> None:
        OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
        OUT_JSON.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    try:
        # Phase 1: Base-only slots=4 for 22B (heavy contexts) and 22C (simultaneous Vision+Text)
        stop_all_basalt()
        cfg4 = make_config("deep-slots4-base", slots=4, with_lora=False)
        log4 = LOG_DIR / "deep-slots4-base.log"
        _, load_s, health = start_server(cfg4, log4)
        print(f"Loaded deep-slots4-base in {load_s}s | VRAM={gpu_vram_mib()} | RAM={free_ram_gib()} GiB", flush=True)
        report["server_base4"] = {"load_s": load_s, "health": health, "vram_idle": gpu_vram_mib(), "free_ram_idle": free_ram_gib()}
        save()

        # 22C first (fresh memory, tests 2 Vis + 2 Txt and 4 Vis simultaneously!)
        report["tests"]["22C_vision_multi"] = run_vision_multi(log4)
        save()

        # 22B Heavy contexts: 4x32K (~128K), 2x64K (~128K), 4x48K (~192K)
        report["tests"]["22B_4x32K"] = run_heavy_scenario(log4, n_agents=4, target_k=32)
        save()
        report["tests"]["22B_2x64K"] = run_heavy_scenario(log4, n_agents=2, target_k=64)
        save()
        report["tests"]["22B_4x48K"] = run_heavy_scenario(log4, n_agents=4, target_k=48)
        save()

        # Phase 2: slots=4 WITH OpenUncensored LoRA for 22D (4x base vs 4x lora vs 2+2 mixed)
        stop_all_basalt()
        cfg4l = make_config("deep-slots4-lora", slots=4, with_lora=True)
        log4l = LOG_DIR / "deep-slots4-lora.log"
        _, load_sl, health_l = start_server(cfg4l, log4l)
        print(f"\nLoaded deep-slots4-lora in {load_sl}s | VRAM={gpu_vram_mib()} | RAM={free_ram_gib()} GiB", flush=True)
        report["server_lora4"] = {"load_s": load_sl, "health": health_l, "vram_idle": gpu_vram_mib(), "free_ram_idle": free_ram_gib()}
        report["tests"]["22D_mixed_lora"] = run_mixed_lora_multi(log4l)
        save()
    finally:
        stop_all_basalt()

    print(f"\nALL 22B/C/D TESTS COMPLETE -> {OUT_JSON}", flush=True)


if __name__ == "__main__":
    main()
