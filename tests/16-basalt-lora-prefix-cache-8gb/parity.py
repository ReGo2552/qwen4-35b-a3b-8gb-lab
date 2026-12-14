"""Compare direct decoding with the same saved HTTP request on a cache hit and miss."""

import argparse
import json
import runpy
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace


HERE = Path(__file__).resolve().parent
harness = runpy.run_path(str(HERE / "bench.py"))
bench = harness["bench"]
note = harness["note"]


def measure(probe, client, body):
    started = time.perf_counter()
    with client.request(probe.CHAT, body) as response:
        answer, result = probe.read_stream(response, started)
        response.read()
    if result["timings"]["draft_n"] or result["timings"]["predicted_n"] != body["max_tokens"]:
        raise RuntimeError("expected direct decoding for the complete token budget")
    return answer, result


def run(probe):
    args = SimpleNamespace(port=bench.PORT, key_file=None, draft="off", prompt=None, tokens=128, sample=False)
    flags = [*bench.CURRENT, "--prompt-cache", "6"]
    request_path = bench.LOGS / "matched-request.log"
    with harness["server"]("parity-warm", harness["NEW"], 8192, flags):
        client = probe.Client(args)
        client.control("load", bench.TARGET)
        body = dict(client.body, lora=bench.TARGET, stream=True, stream_options={"include_usage": True})
        first = {"role": "user", "content": probe.FIRST}
        answer, priming = measure(probe, client, dict(body, messages=[first]))
        if priming["timings"]["cache_n"]:
            raise RuntimeError("fresh server reused the priming request")
        body["messages"] = [first, {"role": "assistant", "content": answer},
                            {"role": "user", "content": probe.NEXT}]
        request_path.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
        signature = probe.digest(body)
        note("parity_request", request_sha256=signature, body=body)
        _, warm = measure(probe, client, json.loads(request_path.read_bytes()))
        note("parity_trial", profile="parity-warm", case="warm", request_sha256=signature, **warm)
        client.control("unload", bench.TARGET)
        client.control("load", bench.TARGET)
        _, reloaded = measure(probe, client, json.loads(request_path.read_bytes()))
        note("parity_trial", profile="parity-warm", case="cold-after-reload", request_sha256=signature, **reloaded)

    with harness["server"]("parity-cold", harness["NEW"], 8192, flags):
        client = probe.Client(args)
        client.control("load", bench.TARGET)
        saved = json.loads(request_path.read_bytes())
        if probe.digest(saved) != signature:
            raise RuntimeError("saved HTTP request changed")
        _, cold = measure(probe, client, saved)
        note("parity_trial", profile="parity-cold", case="fresh-cold", request_sha256=signature, **cold)

    for label, other in (("fresh-cold", cold), ("cold-after-reload", reloaded)):
        if other["timings"]["cache_n"] or warm["timings"]["cache_n"] < 4000:
            raise RuntimeError("expected a full miss and a warm hit with at least 4000 cached tokens")
        comparison = probe.compare(warm, other)
        note("parity_comparison", reference=label, request_sha256=signature,
             equal_finish=warm["finish"] == other["finish"], **comparison)
        print(json.dumps({"reference": label, **comparison}), flush=True)
    note("parity_comparison", reference="fresh-cold-vs-cold-after-reload", request_sha256=signature,
         equal_finish=cold["finish"] == reloaded["finish"], **probe.compare(cold, reloaded))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suspend-server", action="store_true")
    args = parser.parse_args()
    new = harness["NEW"]
    sys.path.insert(0, str(new / "tests/models/qwen4exp"))
    import check_lora_prefix as probe

    bench.RESULTS = HERE / "parity.jsonl"
    bench.LOGS = HERE / "logs/parity"
    bench.LOGS.mkdir(parents=True, exist_ok=True)
    bench.note = note
    revision = subprocess.check_output(["git", "-C", str(new), "rev-parse", "HEAD"], text=True).strip()
    gpu = subprocess.check_output([bench.DEVICE, "--query-gpu=name,driver_version,power.limit,memory.total",
                                   "--format=csv,noheader"], text=True).strip()
    note("parity_environment", revision=revision, gpu=gpu)
    signal.signal(signal.SIGTERM, lambda *_: signal.raise_signal(signal.SIGINT))
    with harness["dedicated_gpu"](args.suspend_server):
        run(probe)


if __name__ == "__main__":
    main()
