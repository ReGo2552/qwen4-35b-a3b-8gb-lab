"""Profile identical cold and resumed requests on the same Basalt build."""

import argparse
import hashlib
import json
import runpy
import signal
import subprocess
import tempfile
from pathlib import Path


HERE = Path(__file__).resolve().parent
harness = runpy.run_path(str(HERE / "bench.py"))
bench = harness["bench"]
note = harness["note"]


def trace_request(path):
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("R "):
            rows = []
        if line.startswith(("W ", "K ")):
            rows.append(line)
    if not any(row.startswith("W ") for row in rows):
        raise RuntimeError("no per-window decoding telemetry")
    return rows


def measure(drafter, spec, trace, records):
    profile = f"diagnostic-{drafter}"
    flags = ["--pool-workers", "4", "--kv-resident", "20480", "--drafter", drafter, "--spec", str(spec),
             "--expert-cache", "1500", "--adapt-swaps", "0", "--prompt-cache", "6",
             "--decode-timing", "--draft-log", str(trace)]
    initial = "\n".join(f"Record {i:04d} | shard {i % 13} | status ok | duration {20 + i % 71} ms"
                        for i in range(records)) + harness["FIRST"]
    followup = harness["FOLLOWUP"]
    session = f"same-body-{drafter}"
    answer_budget = 128
    with harness["server"](profile, harness["NEW"], 131072, flags) as model:
        history = None
        for label in ("B1", "A1", "A2", "B2"):
            warm = label.startswith("B")
            bench.load(bench.PORT, bench.TARGET, profile)
            try:
                if label == "B1":
                    bench.sample(profile, bench.PORT, model, bench.TARGET, "ru", "warmup", 32)
                if warm:
                    first, _ = bench.stream(bench.PORT, model, bench.TARGET, initial, answer_budget,
                                            session=session)
                    if history is None:
                        history = [{"role": "user", "content": initial},
                                   {"role": "assistant", "content": first}]
                messages = [*history, {"role": "user", "content": followup}]
                signature = hashlib.sha256(json.dumps(messages, sort_keys=True).encode()).hexdigest()
                _, result = bench.stream(bench.PORT, model, bench.TARGET, followup, answer_budget,
                                         history=history, session=session)
                timings = result["timings"]
                note("matched", profile=profile, order=label, resume=warm, messages_sha256=signature,
                     trace=trace_request(trace), **result)
                print(f"{profile} {label}: {timings['cache_n']} cached, "
                      f"{timings['predicted_per_second']} tok/s, TTFT {result['ttft_s']} s", flush=True)
                if (warm and timings["cache_n"] < timings["prompt_n"]) or (not warm and timings["cache_n"]):
                    raise RuntimeError("the measured request did not use the intended cache path")
            finally:
                bench.unload(bench.PORT, bench.TARGET)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suspend-server", action="store_true")
    parser.add_argument("--records", type=int, default=1000)
    args = parser.parse_args()
    bench.RESULTS = HERE / "diagnostics.jsonl"
    bench.LOGS = HERE / "logs/diagnostics"
    bench.LOGS.mkdir(parents=True, exist_ok=True)
    bench.note = note
    revision = subprocess.check_output(["git", "-C", str(harness["NEW"]), "rev-parse", "HEAD"],
                                       text=True).strip()
    gpu = subprocess.check_output([bench.DEVICE, "--query-gpu=name,driver_version,power.limit,memory.total",
                                   "--format=csv,noheader"], text=True).strip()
    note("diagnostic_environment", revision=revision, gpu=gpu, records=args.records)
    signal.signal(signal.SIGTERM, lambda *_: signal.raise_signal(signal.SIGINT))
    with tempfile.TemporaryDirectory(prefix="basalt-window-trace-") as tmp:
        harness["PLACEHOLDERS"][str(Path(tmp))] = "$TRACE_DIR"
        with harness["dedicated_gpu"](args.suspend_server):
            for drafter, spec in (("dflash2", 8), ("mtp", 4)):
                try:
                    measure(drafter, spec, Path(tmp) / f"{drafter}.log", args.records)
                except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
                    note("error", profile=f"diagnostic-{drafter}", error=str(error))


if __name__ == "__main__":
    main()
