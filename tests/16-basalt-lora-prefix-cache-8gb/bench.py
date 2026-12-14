#!/usr/bin/env python3
"""Reproducible WSL2 benchmark for Basalt runtime LoRA + prefix caching (Test 16).

Environment variables (with defaults matching the lab WSL2 layout):
  BASALT_BENCH_ROOT   Base directory containing basalt binary, cuda/lib, routed-adapters
  BASALT_BIN          Path to basalt binary
  BASALT_CUDA_LIB     Path to CUDA 13 shared libraries
  BASALT_MODEL_PACK   Path to Qwen4-35B-A3B-NVFP4.basalt
  BASALT_LORA_ROOT    Path to adapters directory (OpenUncensored, nchapman, trial-14)
  BASALT_PORT         Loopback port (default: 8081)
  BASALT_OUT_JSON     Output JSON path (default: ./results.json)
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import time
import urllib.request
from pathlib import Path

ROOT = Path(os.environ.get("BASALT_BENCH_ROOT", str(Path.home() / ".local/share/basalt-qwen4-lora-test")))
BIN = Path(os.environ.get("BASALT_BIN", str(ROOT / "basalt-v2-prefix-cache-preview/bin/basalt")))
CUDA_LIB = Path(os.environ.get("BASALT_CUDA_LIB", str(ROOT / "cuda/lib")))
PACK = Path(os.environ.get("BASALT_MODEL_PACK", "/mnt/g/models/Qwen4-35B-A3B-Basalt/Qwen4-35B-A3B-NVFP4.basalt"))
LORA_ROOT = Path(os.environ.get("BASALT_LORA_ROOT", str(ROOT / "routed-adapters")))
PORT = int(os.environ.get("BASALT_PORT", "8081"))
BASE_URL = f"http://127.0.0.1:{PORT}"
OUT_JSON = Path(os.environ.get("BASALT_OUT_JSON", "results.json"))

for k in ["http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"]:
    os.environ.pop(k, None)

PROMPT_GO = "Напиши на Go 1.22 потокобезопасный LRU-кэш с TTL и методом Cleanup, без внешних зависимостей, с кратким пояснением."
PROMPT_RU = "Объясни подробно, как работает KV-кэш в трансформерах и почему квантизация KV до NVFP4 экономит видеопамять на длинном контексте."

CONTEXT_32K = "Ниже фрагмент инженерного лога и кода сервиса.\n" + "\n".join(
    f"2026-12-14T10:{i // 60:02d}:{i % 60:02d}Z worker-{i % 7} req_id={i:05d} "
    f"latency_ms={12 + (i * 17) % 180} status={'OK' if i % 23 else 'RETRY'} "
    f"module=sync_engine batch={4 + i % 12} bytes={1024 + (i * 97) % 8192}"
    for i in range(600)
)
TURN1_Q = CONTEXT_32K + "\n\nКратко проанализируй структуру этого лога: какие поля в нём есть, как устроены статусы и на что обратить внимание при мониторинге."
TURN2_Q = "Напиши компактную Go-функцию парсинга одной такой строки лога в struct с обработкой ошибок."
TURN3_Q = "Добавь к этой Go-функции подсчёт p95 latency и доли RETRY по каждому worker."

REQ_RE = re.compile(
    r"prompt (\d+) tokens = (\d+) reused \+ (\d+) read in (\d+) ms \(([\d.]+) tok/s\), "
    r"(\d+) generated in (\d+) ms \(([\d.]+) tok/s\), drafts accepted (\d+) of (\d+)"
)
HIT_RE = re.compile(r"decode expert cache hit rate: ([\d.]+)%")
VRAM_RE = re.compile(r"(\d+) MiB of VRAM free with everything loaded")
ENGLOG_RE = re.compile(r"\[server\] engine log:\s*(\S+)")
LOADED_RE = re.compile(r"\[server\] loaded\s+(.+)")
SSD_RE = re.compile(r"\[server\] warning: (\d+ experts on SSD[^\n]+)")
LORA_MEM_RE = re.compile(r"basalt lora: (generation \d+:[^\n]+)")


def http_post(path: str, body: dict, timeout: int = 300):
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        f"{BASE_URL}{path}",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        t1 = time.perf_counter()
    return json.loads(raw.decode("utf-8")), t1 - t0


def http_chat_stream(messages: list[dict], lora: str | None = None, max_tokens: int = 256):
    body = {
        "model": "qwen4-35b-a3b-nvfp4",
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": 0.0,
        "enable_thinking": False,
        "stream": True,
    }
    if lora:
        body["lora"] = lora
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        f"{BASE_URL}/v1/chat/completions",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.perf_counter()
    ttft = None
    chunks: list[str] = []
    hdr_gen = None
    with urllib.request.urlopen(req, timeout=300) as resp:
        hdr_gen = resp.headers.get("X-LoRA-Generation")
        for raw_line in resp:
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line.startswith("data: "):
                continue
            payload = line[6:]
            if payload == "[DONE]":
                break
            obj = json.loads(payload)
            choices = obj.get("choices") or []
            if choices:
                txt = (choices[0].get("delta") or {}).get("content") or ""
                if txt:
                    if ttft is None:
                        ttft = time.perf_counter() - t0
                    chunks.append(txt)
    total = time.perf_counter() - t0
    return "".join(chunks), ttft or total, total, hdr_gen


def start_server(name: str, extra_args: list[str]):
    log_path = Path(f"/tmp/basalt_bench_{name}.log")
    if log_path.exists():
        log_path.unlink()
    env = os.environ.copy()
    env["LD_LIBRARY_PATH"] = f"{CUDA_LIB}:{env.get('LD_LIBRARY_PATH', '')}"
    cmd = [
        str(BIN), "serve", str(PACK),
        "--alias", "qwen4-35b-a3b-nvfp4",
        "--host", "127.0.0.1", "--port", str(PORT),
        "--max-running", "1",
        "--kv", "nvfp4",
        "--kv-resident", "20480",
        "--ple-io", "direct",
        "--pool-workers", "4",
        *extra_args,
    ]
    log_f = open(log_path, "w", encoding="utf-8")
    t0 = time.perf_counter()
    proc = subprocess.Popen(cmd, stdout=log_f, stderr=subprocess.STDOUT, env=env, start_new_session=True)
    deadline = t0 + 240
    eng_log = None
    while time.perf_counter() < deadline:
        if proc.poll() is not None:
            log_f.close()
            raise RuntimeError(f"Server {name} exited early ({proc.returncode}):\n" + log_path.read_text()[-1500:])
        txt = log_path.read_text(encoding="utf-8", errors="replace")
        if eng_log is None:
            m = ENGLOG_RE.search(txt)
            if m:
                eng_log = Path(m.group(1))
        if "[server] weights  loaded" in txt:
            time.sleep(0.5)
            return proc, log_f, log_path, eng_log, time.perf_counter() - t0
        time.sleep(0.5)
    proc.kill()
    log_f.close()
    raise RuntimeError(f"Server {name} startup timeout")


def stop_server(proc: subprocess.Popen, log_f):
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        proc.wait(timeout=20)
    except Exception:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            pass
    log_f.close()
    time.sleep(2.0)


def read_new_engine(eng_log: Path, offset: int):
    time.sleep(0.15)
    txt = eng_log.read_text(encoding="utf-8", errors="replace")[offset:]
    new_off = offset + len(txt)
    m = list(REQ_RE.finditer(txt))
    mh = list(HIT_RE.finditer(txt))
    rec: dict = {}
    if m:
        g = m[-1].groups()
        rec = {
            "prompt": int(g[0]), "reused": int(g[1]), "read": int(g[2]),
            "prefill_ms": int(g[3]), "prefill_tps": float(g[4]),
            "gen": int(g[5]), "decode_ms": int(g[6]), "decode_tps": float(g[7]),
            "draft_acc": int(g[8]), "draft_att": int(g[9]),
            "draft_pct": round(int(g[8]) / max(int(g[9]), 1) * 100, 1),
        }
    if mh:
        rec["expert_hit_pct"] = float(mh[-1].group(1))
    return rec, new_off


def run_suite(name: str, extra_args: list[str], adapters_to_test: list[tuple[str, str | None]]):
    print(f"\n================ PROFILE: {name} ================", flush=True)
    proc, log_f, log_path, eng_log, load_s = start_server(name, extra_args)
    try:
        srv_txt = log_path.read_text(encoding="utf-8", errors="replace")
        eng_txt = eng_log.read_text(encoding="utf-8", errors="replace") if eng_log and eng_log.exists() else ""
        off = len(eng_txt)
        mv = list(VRAM_RE.finditer(eng_txt))
        ml = LOADED_RE.search(srv_txt)
        ms = SSD_RE.search(srv_txt)
        startup_info: dict = {
            "load_s": round(load_s, 1),
            "vram_free_mib": int(mv[-1].group(1)) if mv else None,
            "loaded": ml.group(1).strip() if ml else None,
            "ssd_warn": ms.group(1).strip() if ms else None,
            "lora_loads": {},
        }

        if "--lora-root" in extra_args:
            for lname in sorted({lora for _, lora in adapters_to_test if lora}):
                res, t_reg = http_post("/v1/load_lora_adapter", {"lora_name": lname})
                startup_info["lora_loads"][lname] = {"resp": res, "load_s": round(t_reg, 2)}
            eng_after = eng_log.read_text(encoding="utf-8", errors="replace")[off:]
            off += len(eng_after)
            startup_info["lora_mem"] = [m.group(1) for m in LORA_MEM_RE.finditer(eng_after)]

        http_chat_stream([{"role": "user", "content": "Say OK"}], max_tokens=8)
        _, off = read_new_engine(eng_log, off)

        runs = []
        for tag, lora in adapters_to_test:
            for label, prompt in [("short_go", PROMPT_GO), ("short_ru", PROMPT_RU)]:
                txt, ttft, tot, hgen = http_chat_stream([{"role": "user", "content": prompt}], lora=lora, max_tokens=256)
                rec, off = read_new_engine(eng_log, off)
                rec.update({
                    "case": f"{tag}_{label}", "lora": lora or "base", "hdr_gen": hgen,
                    "ttft_s": round(ttft, 2), "total_s": round(tot, 2),
                })
                runs.append(rec)
                print(f"  {rec['case']:26s} dec={rec.get('decode_tps')} acc={rec.get('draft_pct')}% hit={rec.get('expert_hit_pct')}% ttft={rec['ttft_s']}s", flush=True)

            msgs = [{"role": "user", "content": TURN1_Q}]
            for turn_tag, q in [("32k_t1_cold", None), ("32k_t2_warm", TURN2_Q), ("32k_t3_warm2", TURN3_Q)]:
                if q is not None:
                    msgs.append({"role": "user", "content": q})
                ans, ttft, tot, hgen = http_chat_stream(msgs, lora=lora, max_tokens=256)
                rec, off = read_new_engine(eng_log, off)
                rec.update({
                    "case": f"{tag}_{turn_tag}", "lora": lora or "base", "hdr_gen": hgen,
                    "ttft_s": round(ttft, 2), "total_s": round(tot, 2),
                })
                runs.append(rec)
                msgs.append({"role": "assistant", "content": ans})
                print(
                    f"  {rec['case']:26s} p={rec.get('prompt')} r={rec.get('reused')} pf={rec.get('prefill_tps')} "
                    f"dec={rec.get('decode_tps')} acc={rec.get('draft_pct')}% hit={rec.get('expert_hit_pct')}% ttft={rec['ttft_s']}s",
                    flush=True,
                )

        return {"name": name, "args": extra_args, "startup": startup_info, "runs": runs}
    finally:
        stop_server(proc, log_f)


PROFILES = [
    ("128k_dflash2_nolora", ["--max-context", "131072", "--drafter", "dflash2", "--spec", "8", "--prompt-cache", "6"], [("base", None)]),
    ("128k_dflash2_lora_auto", ["--max-context", "131072", "--drafter", "dflash2", "--spec", "8", "--lora-root", str(LORA_ROOT), "--prompt-cache", "6"], [("base", None), ("trial14", "trial-14"), ("open", "OpenUncensored")]),
    ("128k_mtp_lora_auto", ["--max-context", "131072", "--drafter", "mtp", "--spec", "4", "--lora-root", str(LORA_ROOT), "--prompt-cache", "6"], [("base", None), ("trial14", "trial-14"), ("open", "OpenUncensored")]),
    ("128k_dflash2_lora_codexflags", ["--max-context", "131072", "--drafter", "dflash2", "--spec", "8", "--expert-cache", "1400", "--adapt-swaps", "0", "--lora-root", str(LORA_ROOT), "--prompt-cache", "6"], [("open", "OpenUncensored")]),
    ("256k_dflash2_lora_auto", ["--max-context", "262144", "--drafter", "dflash2", "--spec", "8", "--lora-root", str(LORA_ROOT), "--prompt-cache", "6"], [("open", "OpenUncensored")]),
    ("256k_mtp_lora_auto", ["--max-context", "262144", "--drafter", "mtp", "--spec", "4", "--lora-root", str(LORA_ROOT), "--prompt-cache", "6"], [("open", "OpenUncensored"), ("nchap", "nchapman"), ("base_warm", None)]),
]

if __name__ == "__main__":
    results = []
    for name, args, adapters in PROFILES:
        results.append(run_suite(name, args, adapters))
        OUT_JSON.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\n=== ALL BENCHMARKS DONE ===", flush=True)
