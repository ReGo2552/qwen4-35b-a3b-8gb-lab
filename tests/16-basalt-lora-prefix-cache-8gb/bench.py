"""Compare Basalt LoRA prefix reuse on a dedicated local WSL2 GPU."""

import argparse
import importlib.util
import json
import os
import re
import signal
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path


HERE = Path(__file__).resolve().parent
HARNESS = HERE.parent / "15-basalt-routed-lora-8gb" / "bench.py"
SPEC = importlib.util.spec_from_file_location("previous_bench", HARNESS)
bench = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bench)

OLD = bench.SOURCE
NEW = bench.ROOT / "basalt-v2-prefix-cache-preview"
PROFILES = {
    "128k-mtp": (131072, "mtp", 4, 2250),
    "128k-dflash2": (131072, "dflash2", 8, 2250),
    "256k-mtp": (262144, "mtp", 4, 4000),
    "256k-dflash2": (262144, "dflash2", 8, 4000),
}
SHORT = "\n".join(f"Item {i:04d} has status OK in segment {i % 11}." for i in range(300))
FIRST = "\nSummarize observations using three concise paragraphs."
FOLLOWUP = "Explain the significance and limits of these observations in at least 100 words."
PLACEHOLDERS = {
    str(bench.PACK): "$MODEL_PACK",
    str(bench.ROOT): "$BASALT_BENCH_ROOT",
    str(HERE): "$TEST_DIR",
    str(Path.home()): "$USER_HOME",
}


def public(value):
    if isinstance(value, str):
        for path, replacement in PLACEHOLDERS.items():
            value = value.replace(path, replacement)
        return value
    if isinstance(value, dict):
        return {key: public(item) for key, item in value.items()}
    if isinstance(value, list):
        return [public(item) for item in value]
    return value


def note(kind, **fields):
    record = {"kind": kind, "timestamp": time.time(), **public(fields)}
    with bench.RESULTS.open("a", encoding="utf-8") as file:
        file.write(json.dumps(record, ensure_ascii=False) + "\n")
    if kind in {"launch", "ready", "restored", "exclusive_begin", "error", "probe"}:
        print(json.dumps({key: value for key, value in record.items() if key != "command"}), flush=True)


def binary_ready(port, process, timeout=220):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if process.poll() is not None:
            raise RuntimeError(f"server exited with {process.returncode}")
        try:
            health = bench.request(port, "/health", timeout=3)
            if health.get("loaded"):
                return health["model"], health["max_context"]
        except (OSError, RuntimeError):
            pass
        time.sleep(1)
    raise TimeoutError(f"server on port {port} did not finish loading")


def listener():
    line = subprocess.check_output(["ss", "-H", "-ltnp", "sport", "=", ":8080"], text=True).strip()
    if not line:
        return None
    pids = set(re.findall(r"pid=(\d+)", line))
    if len(pids) != 1:
        raise RuntimeError("port 8080 has an unidentified or ambiguous listener")
    return int(pids.pop())


@contextmanager
def dedicated_gpu(suspend_server):
    pid = listener()
    if pid is None:
        yield
        return
    if not suspend_server:
        raise RuntimeError("port 8080 is occupied; use --suspend-server for the local Basalt instance")
    proc = Path(f"/proc/{pid}")
    cwd = (proc / "cwd").resolve(strict=True)
    original = (proc / "cmdline").read_bytes().rstrip(b"\0").split(b"\0")
    if cwd not in (OLD.resolve(), NEW.resolve()) or original[1:3] != [b"-m", b"serve.server"]:
        raise RuntimeError("port 8080 does not belong to an expected Basalt checkout")
    env = dict(item.split(b"=", 1) for item in (proc / "environ").read_bytes().split(b"\0") if item)
    python = cwd / ".venv/bin/python"
    if not python.is_file():
        raise RuntimeError("cannot locate the original server's Python environment")
    health = bench.request(8080, "/health")
    expected = health["model"], health["max_context"]
    adapters = [row["lora_name"] for row in bench.request(8080, "/v1/lora_adapters")["data"]]
    status = bench.request(8080, "/status")
    concurrency = status.get("concurrency") or {}
    if status.get("busy") or status.get("queued") or concurrency.get("running") or concurrency.get("queued"):
        raise RuntimeError("the original server has requests in progress")

    note("exclusive_begin", model=expected[0], context=expected[1], adapters=adapters)
    os.kill(pid, signal.SIGTERM)
    try:
        stopped = time.monotonic() + 40
        while listener() == pid and time.monotonic() < stopped:
            time.sleep(0.5)
        if listener() is not None:
            raise RuntimeError("the original server did not release port 8080")
        time.sleep(2)
        yield
    finally:
        if listener() is None:
            with (bench.LOGS / "restored-server.log").open("ab") as log:
                process = subprocess.Popen([str(python), *map(os.fsdecode, original[1:])], env=env,
                                           cwd=cwd, stdin=subprocess.DEVNULL, stdout=log,
                                           stderr=subprocess.STDOUT, start_new_session=True)
            if binary_ready(8080, process) != expected:
                raise RuntimeError("restored model does not match the original server")
        for adapter in adapters:
            if adapter not in [row["lora_name"] for row in bench.request(8080, "/v1/lora_adapters")["data"]]:
                bench.load(8080, adapter, "restored")
        restored = [row["lora_name"] for row in bench.request(8080, "/v1/lora_adapters")["data"]]
        if sorted(restored) != sorted(adapters):
            raise RuntimeError("restored adapter registry does not match")
        note("restored", model=expected[0], context=expected[1], adapters=restored)


def pair(profile, model, name, first_prompt):
    key = f"prefix-bench-{profile}-{name}"
    answer = bench.sample(profile, bench.PORT, model, bench.TARGET, f"{name}-first", 1, 128,
                          prompt=first_prompt, session=key)
    history = [{"role": "user", "content": first_prompt}, {"role": "assistant", "content": answer}]
    bench.sample(profile, bench.PORT, model, bench.TARGET, f"{name}-next", 1, 128, prompt=FOLLOWUP,
                 history=history, session=key)


def retain_engine_log(profile, before):
    text = (bench.LOGS / f"{profile}.log").read_text(encoding="utf-8", errors="replace")
    match = re.search(r"engine log: (.+)", text)
    if match and (path := Path(match[1].strip())).is_file():
        previous_inode, offset = before.get(path, (None, 0))
        with path.open("rb") as file:
            current = os.fstat(file.fileno())
            if current.st_ino == previous_inode and current.st_size >= offset:
                file.seek(offset)
            lines = file.read().decode(encoding="utf-8", errors="replace")
        (bench.LOGS / f"{profile}-engine.log").write_text(lines, encoding="utf-8")
        placement = [line for line in lines.splitlines() if re.search(
            r"expert cache|expert slots|experts on SSD|prefix reuse|cache pool", line, re.I)]
        note("placement", profile=profile, lines=placement[:18])


@contextmanager
def server(profile, source, context, flags):
    bench.SOURCE = source
    before = {}
    for path in (Path.home() / ".cache/basalt").glob("*/engine.log"):
        stat = path.stat()
        before[path] = stat.st_ino, stat.st_size
    with bench.monitoring(profile):
        process, model = bench.start_server(profile, bench.PORT, context, "nvfp4", "direct", flags,
                                            bench.ADAPTER_ROOT)
        try:
            yield model
        finally:
            bench.stop_server(process)
            retain_engine_log(profile, before)


def run_probe(profile, prompt_cache, reference=None):
    flags = [*bench.CURRENT, "--prompt-cache", str(prompt_cache)]
    with server(profile, NEW, 8192, flags):
        probe = NEW / "tests/models/qwen4exp/check_lora_prefix.py"
        args = [str(NEW / ".venv/bin/python"), str(probe), "--port", str(bench.PORT),
                "--adapter", "OpenUncensored", "--adapter", "nchapman", "--expect",
                "warm" if prompt_cache else "cold"]
        if reference:
            args += ["--against", str(reference)]
        path = bench.LOGS / f"{profile}-probe.log"
        env = dict(os.environ, NO_PROXY="127.0.0.1,localhost", no_proxy="127.0.0.1,localhost")
        with path.open("wb") as file, (bench.LOGS / f"{profile}-probe-stderr.log").open("wb") as errors:
            run = subprocess.run(args, cwd=NEW, env=env, stdout=file, stderr=errors, timeout=360)
        result = json.loads(path.read_bytes())
        cases = {}
        for name, pair_rows in result["cases"].items():
            cases[name] = {turn: {key: row.get(key) for key in ("timings", "ttft_s", "wall_s",
                            "finish", "generation", "comparison")} for turn, row in pair_rows.items()}
        note("probe", profile=profile, return_code=run.returncode, failures=result["failures"], cases=cases)
        return path


def performance(profile_name, expert_cache, long_pairs):
    context, drafter, width, records = PROFILES[profile_name]
    flags = ["--pool-workers", "4", "--kv-resident", "20480", "--drafter", drafter, "--spec", str(width),
             "--expert-cache", str(expert_cache), "--adapt-swaps", "0", "--prompt-cache", "6"]
    for label, source in (("A1", OLD), ("B1", NEW), ("B2", NEW), ("A2", OLD)):
        profile = f"{profile_name}-{label}"
        try:
            with server(profile, source, context, flags) as model:
                bench.load(bench.PORT, bench.TARGET, profile)
                bench.sample(profile, bench.PORT, model, bench.TARGET, "ru", "warmup", 32)
                pair(profile, model, "short", SHORT + FIRST)
                if long_pairs and label.endswith("1"):
                    story = "\n".join(f"Record {i:04d} | shard {i % 13} | status ok | "
                                      f"duration {20 + i % 71} ms" for i in range(records))
                    pair(profile, model, "long", story + FIRST)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            note("error", profile=profile, error=str(error))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suspend-server", action="store_true")
    parser.add_argument("--only", choices=("checks", *PROFILES), nargs="+",
                        default=("checks", *PROFILES))
    parser.add_argument("--expert-cache", type=int, default=1500)
    parser.add_argument("--skip-long", action="store_true")
    parser.add_argument("--run-name", default="runs")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", args.run_name):
        parser.error("--run-name must be a simple filename stem")
    bench.RESULTS = HERE / f"{args.run_name}.jsonl"
    bench.LOGS = HERE / "logs" / args.run_name
    bench.LOGS.mkdir(parents=True, exist_ok=True)
    bench.note = note
    revs = {label: subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"],
                                           text=True).strip() for label, source in (("A", OLD), ("B", NEW))}
    for source in (OLD, NEW):
        if not (source / "bin/basalt").is_file() or not (source / ".venv/bin/python").is_file():
            parser.error(f"missing Basalt build or Python environment in {source.name}")
    if not bench.PACK.is_file() or not (bench.ADAPTER_ROOT / bench.TARGET / "adapter_model.safetensors").is_file():
        parser.error("missing model pack or OpenUncensored adapter")
    gpu = subprocess.check_output([bench.DEVICE, "--query-gpu=name,driver_version,power.limit,memory.total",
                                   "--format=csv,noheader"], text=True).strip()
    note("environment", revisions=revs, gpu=gpu, pack_size=bench.PACK.stat().st_size,
         expert_cache=args.expert_cache, profiles=args.only)
    signal.signal(signal.SIGTERM, lambda *_: signal.raise_signal(signal.SIGINT))
    with dedicated_gpu(args.suspend_server):
        if "checks" in args.only:
            cold = None
            for label, cache in (("8k-direct-cold", 0), ("8k-direct-warm", 6)):
                try:
                    result = run_probe(label, cache, cold)
                    if not cache and not json.loads(result.read_bytes())["failures"]:
                        cold = result
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                    note("error", profile=label, error=str(error))
        for profile in PROFILES:
            if profile in args.only:
                performance(profile, args.expert_cache, not args.skip_long)


if __name__ == "__main__":
    main()
