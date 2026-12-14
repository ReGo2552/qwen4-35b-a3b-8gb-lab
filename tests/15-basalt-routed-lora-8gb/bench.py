"""Compare local Basalt LoRA profiles with short and long text requests."""

import argparse
import hashlib
import http.client
import json
import os
import re
import signal
import statistics
import subprocess
import threading
import time
from contextlib import contextmanager
from pathlib import Path


DEFAULT_ROOT = Path.home() / ".local/share/basalt-qwen4-lora-test"
ROOT = Path(os.environ.get("BASALT_BENCH_ROOT", DEFAULT_ROOT)).expanduser().resolve()
SOURCE = ROOT / "basalt-v2-routed-preview"
DEFAULT_PACK = ROOT / "models/Qwen4-35B-A3B-NVFP4.basalt"
PACK = Path(os.environ.get("BASALT_MODEL_PACK", DEFAULT_PACK)).expanduser().resolve()
ADAPTER_ROOT = ROOT / "routed-adapters"
PORT = 18085
MODEL = "qwen4-35b-a3b-nvfp4"
TARGET = "OpenUncensored"
HERE = Path(__file__).resolve().parent
RESULTS = HERE / "runs.jsonl"
LOGS = HERE / "logs"
DEVICE = "/usr/lib/wsl/lib/nvidia-smi"

PROMPTS = {
    "ru": "Напиши подробное объяснение для разработчика. Как PostgreSQL использует MVCC, "
          "почему транзакции видят разные версии строки, как это связано с VACUUM, "
          "индексами и уровнями изоляции? Приведи последовательный пример с двумя "
          "транзакциями. Разбей ответ на семь пронумерованных частей, минимум 500 слов.",
    "go": "Write a complete Go implementation of a generic bounded ring buffer with Push, "
          "Pop, Peek, Reset and Len. Return one Go file containing the implementation and "
          "a detailed table-driven unit test for wraparound, empty, full and reset. "
          "Include all imports and doc comments. Aim for at least 75 lines of code.",
}

CURRENT = ["--spec", "0", "--reproducible", "--adapt-swaps", "0", "--expert-cache", "1700", "--kv-pool", "full"]


def note(kind, **fields):
    row = {"kind": kind, "timestamp": time.time(), **fields}
    with RESULTS.open("a", encoding="utf-8") as file:
        file.write(json.dumps(row, ensure_ascii=False) + "\n")
    if kind == "sample":
        t = row["timings"]
        print(f"{row['profile']} {row['adapter'] or 'base'} {row['prompt']}: "
              f"{t.get('predicted_per_second')} tok/s, {t.get('predicted_n')} tokens, "
              f"TTFT {row['ttft_s']:.2f}s", flush=True)
    elif kind in {"ready", "error", "restored", "shortlist"}:
        print(f"{kind} {fields}", flush=True)
    return row


def request(port, route, body=None, timeout=360):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        connection.request("POST" if body is not None else "GET", route,
                           json.dumps(body) if body is not None else None,
                           {"Content-Type": "application/json"})
        response = connection.getresponse()
        raw = response.read()
        if response.status != 200:
            raise RuntimeError(f"{route} HTTP {response.status}: {raw[:800].decode(errors='replace')}")
        return json.loads(raw)
    finally:
        connection.close()


def stream(port, model, adapter, prompt, tokens, history=None, session=None):
    messages = [*(history or []), {"role": "user", "content": prompt}]
    body = {"model": model, "messages": messages, "max_tokens": tokens, "temperature": 0,
            "enable_thinking": False, "stream": True, "stream_options": {"include_usage": True}}
    if adapter:
        body["lora"] = adapter
    if session:
        body["session_id"] = session
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=480)
    started = time.monotonic()
    first = None
    timings, usage, finish = {}, {}, None
    fragments = []
    try:
        connection.request("POST", "/v1/chat/completions", json.dumps(body), {"Content-Type": "application/json"})
        response = connection.getresponse()
        generation = response.getheader("X-LoRA-Generation")
        if response.status != 200 or bool(generation) != bool(adapter):
            raw = response.read(800).decode(errors="replace")
            raise RuntimeError(f"chat HTTP {response.status}, adapter generation {generation}: {raw}")
        for line in response:
            if not line.startswith(b"data: "):
                continue
            data = line[6:].strip()
            if data == b"[DONE]":
                break
            event = json.loads(data)
            if event.get("error"):
                raise RuntimeError(f"stream: {event['error']}")
            timings = event.get("timings") or timings
            usage = event.get("usage") or usage
            for choice in event.get("choices", []):
                content = choice.get("delta", {}).get("content")
                if content:
                    if first is None:
                        first = time.monotonic() - started
                    fragments.append(content)
                finish = choice.get("finish_reason") or finish
    finally:
        connection.close()
    if first is None or not timings.get("predicted_n"):
        raise RuntimeError(f"missing generated content or engine timings: {finish=}, {timings=}")
    text = "".join(fragments)
    result = {"timings": timings, "usage": usage, "finish": finish, "ttft_s": round(first, 4),
              "wall_s": round(time.monotonic() - started, 4), "generation": generation,
              "output_sha256": hashlib.sha256(text.encode()).hexdigest()}
    return text, result


def load(port, adapter, profile):
    start = time.monotonic()
    receipt = request(port, "/v1/load_lora_adapter", {"lora_name": adapter})
    note("adapter_load", profile=profile, adapter=adapter, duration_s=round(time.monotonic()-start, 4), **receipt)


def unload(port, adapter):
    request(port, "/v1/unload_lora_adapter", {"lora_name": adapter})


def sample(profile, port, model, adapter, prompt_name, repetition, tokens=256, prompt=None, **extra):
    text, result = stream(port, model, adapter, PROMPTS[prompt_name] if prompt is None else prompt, tokens, **extra)
    note("sample", profile=profile, adapter=adapter, prompt=prompt_name, repetition=repetition,
         token_cap=tokens, **result)
    return text


def gpu():
    output = subprocess.check_output([DEVICE, "--query-gpu=memory.used,memory.free,power.draw",
                                     "--format=csv,noheader,nounits"], text=True, timeout=6)
    used, free, power = output.splitlines()[0].split(",")
    return int(used), int(free), float(power)


@contextmanager
def monitoring(profile):
    stop = threading.Event()
    observed = []

    def monitor():
        while not stop.is_set():
            try:
                mem = {r.split(":")[0]: int(r.split()[1]) for r in Path("/proc/meminfo").read_text().splitlines()}
                observed.append((*gpu(), mem["MemAvailable"], mem["SwapTotal"]-mem["SwapFree"]))
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
            stop.wait(1.0)

    worker = threading.Thread(target=monitor, daemon=True)
    worker.start()
    try:
        yield
    finally:
        stop.set()
        worker.join(timeout=8)
        if observed:
            note("resources", profile=profile, polls=len(observed), peak_gpu_used_mib=max(x[0] for x in observed),
                 min_gpu_free_mib=min(x[1] for x in observed), peak_power_w=max(x[2] for x in observed),
                 min_ram_available_mib=min(x[3] for x in observed)//1024,
                 swap_change_mib=(max(x[4] for x in observed)-observed[0][4])//1024)


def command(port, context, kv, ple, flags, adapters):
    exe = SOURCE / "bin/basalt"
    args = [str(exe), "serve", str(PACK), "--alias", MODEL, "--host", "127.0.0.1", "--port", str(port),
            "--max-context", str(context), "--max-running", "1", "--kv", kv, "--ple-io", ple, *flags]
    if adapters:
        args += ["--lora-root", str(adapters)]
    return args


def start_server(profile, port, context, kv, ple, flags, adapters):
    args = command(port, context, kv, ple, flags, adapters)
    log_path = LOGS / f"{profile}.log"
    note("launch", profile=profile, command=args)
    env = dict(os.environ, LD_LIBRARY_PATH=f"{ROOT}/cuda/lib:/usr/lib/wsl/lib:{os.environ.get('LD_LIBRARY_PATH', '')}")
    with log_path.open("wb") as log:
        process = subprocess.Popen(args, cwd=SOURCE, env=env, stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        started = time.monotonic()
        while time.monotonic() - started < 210:
            if process.poll() is not None:
                raise RuntimeError(f"Basalt exited {process.returncode}: {log_path.read_text()[-1600:]}")
            try:
                rows = request(port, "/v1/models", timeout=3).get("data", [])
                if rows and rows[0].get("status", {}).get("value") == "loaded":
                    note("ready", profile=profile, startup_s=round(time.monotonic()-started, 2))
                    return process, rows[0]["id"]
                if rows and rows[0].get("status", {}).get("value") == "error":
                    raise ValueError(f"model failed to load: {rows[0]}")
            except (OSError, http.client.HTTPException, RuntimeError):
                pass
            time.sleep(1)
        raise TimeoutError(f"model did not become ready: {log_path.read_text()[-1600:]}")
    except BaseException:
        stop_server(process)
        raise


def stop_server(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=25)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=15)


def abba(profile, port, model, adapter, prompts, other=()):
    if adapter:
        load(port, adapter, profile)
    try:
        sample(profile, port, model, adapter, "ru", "warmup", 32)
        for p in prompts:
            for repetition, selection in enumerate((None, adapter, adapter, None) if adapter else (None, None), 1):
                sample(profile, port, model, selection, p, repetition)
    finally:
        if adapter:
            unload(port, adapter)
    for selection in other:
        load(port, selection, profile)
        try:
            for p in prompts:
                for repetition in (1, 2):
                    sample(profile, port, model, selection, p, repetition)
        finally:
            unload(port, selection)


def profile(name, flags, adapter_dir, *, context=8192, kv="nvfp4", ple="direct", other=(),
            prompts=("ru", "go"), length=0, repeat_prefix=False):
    with monitoring(name):
        process = None
        try:
            process, model = start_server(name, PORT, context, kv, ple, flags, adapter_dir)
            abba(name, PORT, model, TARGET if adapter_dir else None, prompts, other)
            if length:
                prefix = "\n".join(f"Record {i:04d} | shard {i%13} | status ok | duration {20+i%71} ms" for i in range(length))
                text = prefix + "\nSummarize the records in detailed Russian prose with examples and caveats, at least 400 words."
                for adapter in (None, TARGET) if adapter_dir else (None,):
                    if adapter:
                        load(PORT, adapter, name)
                    try:
                        sample(name, PORT, model, adapter, "long", 1, prompt=text)
                    finally:
                        if adapter:
                            unload(PORT, adapter)
            if repeat_prefix:
                prev = "\n".join(f"Item {i:04d} has status OK in segment {i%11}." for i in range(300))
                first_prompt = prev + "\nSummarize observations using three concise paragraphs."
                for adapter in (None, TARGET) if adapter_dir else (None,):
                    if adapter:
                        load(PORT, adapter, name)
                    try:
                        key = f"lo-ra-bench-{name}-{adapter or 'base'}-{time.time_ns()}"
                        answer = sample(name, PORT, model, adapter, "prefix-first", 1, 128, first_prompt, session=key)
                        history = [{"role": "user", "content": first_prompt}, {"role": "assistant", "content": answer}]
                        sample(name, PORT, model, adapter, "prefix-next", 1, 128,
                               "Explain the significance and limits of these observations in at least 100 words.",
                               history=history, session=key)
                    finally:
                        if adapter:
                            unload(PORT, adapter)
        except (OSError, RuntimeError, ValueError, http.client.HTTPException) as error:
            note("error", profile=name, error=str(error))
        finally:
            if process:
                stop_server(process)
    time.sleep(2)


def active_server():
    connection = subprocess.check_output(["ss", "-H", "-ltnp", "sport", "=", ":8080"], text=True)
    match = re.search(r"pid=(\d+)", connection)
    if not match:
        raise RuntimeError("no existing Basalt listener on 8080")
    pid = int(match[1])
    proc = Path(f"/proc/{pid}")
    argv = (proc / "cmdline").read_bytes().split(b"\0")
    if (proc / "cwd").resolve() != SOURCE or b"--lora-root" not in argv or b"--spec" not in argv:
        raise RuntimeError(f"PID {pid} does not match the user's routed Basalt server")
    adapters = [x["lora_name"] for x in request(8080, "/v1/lora_adapters")["data"]]
    return pid, adapters


def stop_active(pid):
    os.kill(pid, signal.SIGTERM)
    for _ in range(45):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        time.sleep(1)
    raise TimeoutError(f"original server did not stop, PID {pid}")


def restore(adapters):
    process, _ = start_server("restore", 8080, 8192, "nvfp4", "direct", CURRENT, ADAPTER_ROOT)
    for adapter in adapters:
        load(8080, adapter, "restore")
    note("restored", port=8080, pid=process.pid, adapters=adapters)


def best(names):
    rows = [json.loads(line) for line in RESULTS.read_text(encoding="utf-8").splitlines()]
    scores = {}
    for name in names:
        per_prompt = []
        for prompt in PROMPTS:
            values = [r["timings"]["predicted_per_second"] for r in rows
                      if r["kind"] == "sample" and r["profile"] == name and r["adapter"] == TARGET
                      and r["prompt"] == prompt and r["repetition"] != "warmup" and r["timings"]["predicted_n"] >= 128]
            if len(values) >= 2:
                per_prompt.append(statistics.median(values))
        if len(per_prompt) == len(PROMPTS):
            scores[name] = statistics.geometric_mean(per_prompt)
    if not scores:
        raise RuntimeError("no valid LoRA profile can be ranked")
    winner = max(scores, key=scores.get)
    note("shortlist", scores=scores, winner=winner)
    return winner


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--restore-only", nargs="*", metavar="ADAPTER")
    args = parser.parse_args()
    LOGS.mkdir(exist_ok=True)
    if args.restore_only is not None:
        restore(args.restore_only)
        return
    pid, loaded = active_server()
    if TARGET not in loaded:
        raise RuntimeError(f"control requires the existing {TARGET} adapter")
    note("environment", gpu=subprocess.check_output([DEVICE, "--query-gpu=name,driver_version,power.limit", "--format=csv,noheader"], text=True).strip(),
         kernel=os.uname().release, commit=subprocess.check_output(["git", "-C", str(SOURCE), "rev-parse", "HEAD"], text=True).strip(),
         pack_size=PACK.stat().st_size, source_pid=pid, original_adapters=loaded)
    with monitoring("current"):
        for p in PROMPTS:
            for repetition, adapter in enumerate((None, TARGET, TARGET, None), 1):
                sample("current", 8080, MODEL, adapter, p, repetition)
    note("exclusive_begin", original_pid=pid)
    stop_active(pid)
    try:
        adapters = ROOT / "benchmark-adapters"
        adapters.mkdir(exist_ok=True)
        import shutil
        for name in (TARGET, "nchapman", "trial-14", "pi"):
            source = (ROOT / "adapters" if name == "pi" else ADAPTER_ROOT) / name
            dest = adapters / name
            dest.mkdir(exist_ok=True)
            for f in ("adapter_config.json", "adapter_model.safetensors"):
                shutil.copyfile(source / f, dest / f)
        screen = {"auto-off": ["--spec", "0"], **{
            f"{drafter}-{spec}": ["--spec", str(spec), "--drafter", drafter]
            for drafter in ("dflash2", "mtp") for spec in (4, 8)
        }}
        profile("stock-dflash2-8", screen["dflash2-8"], None, repeat_prefix=True)
        for name, flags in screen.items():
            profile(name, flags, adapters)
        fast = screen[best(screen)]
        options = {
            "confirm-auto": (fast, "nvfp4", "direct"),
            "fixed": (fast + CURRENT[2:], "nvfp4", "direct"),
            "kv-int8": (fast, "int8", "direct"),
            "pool-4": (fast + ["--pool-workers", "4"], "nvfp4", "direct"),
            "pool-6": (fast + ["--pool-workers", "6"], "nvfp4", "direct"),
            "ple-ram": (fast, "nvfp4", "ram"),
        }
        for name, (flags, kv, ple) in options.items():
            profile(name, flags, adapters, kv=kv, ple=ple,
                    other=("pi", "trial-14", "nchapman") if name == "confirm-auto" else (),
                    repeat_prefix=name == "confirm-auto")
        winner = best(options)
        flags, kv, ple = options[winner]
        long_flags = [f for f in flags]
        if "--expert-cache" in long_flags:
            for flag in ("--expert-cache", "--kv-pool"):
                i = long_flags.index(flag)
                del long_flags[i:i+2]
        profile("context-32k", long_flags, adapters, kv=kv, ple=ple, context=32768, prompts=("go",), length=500)
        profile("context-128k", long_flags+["--kv-resident", "20480"], adapters, kv=kv, ple=ple,
                context=131072, prompts=("go",), length=2250)
        profile("context-256k", long_flags+["--kv-resident", "20480"], adapters, kv=kv, ple=ple,
                context=262144, prompts=("go",), length=4000)
    finally:
        restore(loaded)


if __name__ == "__main__":
    main()
