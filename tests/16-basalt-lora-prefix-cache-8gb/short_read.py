"""Recheck the saved direct request with the verifier short-read path disabled."""

import argparse
import json
import runpy
import signal
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace


HERE = Path(__file__).resolve().parent
parity = runpy.run_path(str(HERE / "parity.py"))
harness = parity["harness"]
bench = parity["bench"]
note = parity["note"]
measure = parity["measure"]


def saved_request(probe):
    log = [json.loads(line) for line in (HERE / "parity.jsonl").read_text(encoding="utf-8").splitlines()]
    [original] = [row for row in log if row["kind"] == "parity_request"]
    [warm] = [row for row in log if row.get("case") == "warm"]
    body = original["body"]
    signature = probe.digest(body)
    if signature != original["request_sha256"] or signature != warm["request_sha256"]:
        raise RuntimeError("the saved request does not match the previous parity run")
    return body, signature, warm["timings"]["cache_n"], warm["usage"]["prompt_tokens"]


def prime_exact_prefix(client, body, boundary, total):
    template = {key: value for key, value in body.items() if key != "lora"}
    text = bench.request(bench.PORT, "/apply-template", template)["prompt"]

    def tokenize(prompt):
        return bench.request(bench.PORT, "/tokenize", {"content": prompt})["tokens"]

    ids = tokenize(text)
    if len(ids) != total:
        raise RuntimeError("the rendered prompt does not reproduce the saved prompt length")
    want = ids[:boundary]
    prefix = bench.request(bench.PORT, "/detokenize", {"tokens": want})["content"]
    if tokenize(prefix) != want:
        raise RuntimeError("the saved prefix could not be losslessly converted to text")
    result = client.api("completions", {"model": body["model"], "lora": body["lora"],
                                       "session_id": body["session_id"], "prompt": prefix,
                                       "max_tokens": 1, "temperature": 0})
    if result["usage"]["prompt_tokens"] != boundary:
        raise RuntimeError("the raw priming request did not end at the required boundary")
    note("short_read_prime", method="exact-prefix", prompt_tokens=boundary,
         completion_tokens=result["usage"]["completion_tokens"])


def rebind(client):
    client.control("unload", bench.TARGET)
    client.control("load", bench.TARGET)


def trial(probe, client, body, case, signature, expected_cache, expected_total):
    _, row = measure(probe, client, body)
    note("short_read_trial", case=case, request_sha256=signature, **row)
    if row["usage"]["prompt_tokens"] != expected_total:
        raise RuntimeError("the measured prompt length does not match the original run")
    if row["timings"]["cache_n"] != expected_cache:
        raise RuntimeError(f"{case}: expected {expected_cache} reused tokens, got {row['timings']['cache_n']}")
    return row


def compare(probe, label, actual, reference, signature):
    result = probe.compare(actual, reference)
    note("short_read_comparison", reference=label, request_sha256=signature,
         equal_finish=actual["finish"] == reference["finish"], **result)
    print(json.dumps({"reference": label, **result}), flush=True)


def run(probe):
    body, signature, boundary, total = saved_request(probe)
    note("short_read_request", request_sha256=signature, expected_cache=boundary, prompt_tokens=total)
    args = SimpleNamespace(port=bench.PORT, key_file=None, draft="off", prompt=None, tokens=128, sample=False)
    common = [*bench.CURRENT, "--prompt-cache", "6"]
    flags = [*common, "--short-read", "0"]
    raw_prime = False
    with harness["server"]("short-read-off-warm", harness["NEW"], 8192, flags):
        client = probe.Client(args)
        client.control("load", bench.TARGET)
        first_answer, _ = measure(probe, client, dict(body, messages=body["messages"][:1]))
        _, warm = measure(probe, client, body)
        note("short_read_prime", method="saved-first-turn", answer_equal=first_answer == body["messages"][1]["content"],
             matched_cache=warm["timings"]["cache_n"])
        if warm["timings"]["cache_n"] != boundary:
            note("short_read_rejected_trial", reason="different cache boundary", timings=warm["timings"])
            raw_prime = True
            rebind(client)
            prime_exact_prefix(client, body, boundary, total)
            warm = trial(probe, client, body, "off-warm", signature, boundary, total)
        else:
            if warm["usage"]["prompt_tokens"] != total:
                raise RuntimeError("the warm request did not reproduce the saved prompt length")
            note("short_read_trial", case="off-warm", request_sha256=signature, **warm)
        rebind(client)
        reload_cold = trial(probe, client, body, "off-cold-after-reload", signature, 0, total)

    with harness["server"]("short-read-off-cold", harness["NEW"], 8192, flags):
        client = probe.Client(args)
        client.control("load", bench.TARGET)
        fresh_cold = trial(probe, client, body, "off-fresh-cold", signature, 0, total)
    compare(probe, "off-warm-vs-fresh-cold", warm, fresh_cold, signature)
    compare(probe, "off-warm-vs-cold-after-reload", warm, reload_cold, signature)
    compare(probe, "off-fresh-cold-vs-cold-after-reload", fresh_cold, reload_cold, signature)

    if raw_prime:
        # A separate default run uses the same priming method and boundary so
        # the fallback does not also change how the saved prefix was computed.
        with harness["server"]("short-read-default-raw", harness["NEW"], 8192, common):
            client = probe.Client(args)
            client.control("load", bench.TARGET)
            prime_exact_prefix(client, body, boundary, total)
            default_warm = trial(probe, client, body, "default-raw-warm", signature, boundary, total)
            rebind(client)
            default_cold = trial(probe, client, body, "default-raw-cold", signature, 0, total)
        compare(probe, "default-raw-warm-vs-cold", default_warm, default_cold, signature)
        compare(probe, "off-warm-vs-default-raw-warm", warm, default_warm, signature)
        compare(probe, "off-fresh-cold-vs-default-raw-cold", fresh_cold, default_cold, signature)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suspend-server", action="store_true")
    args = parser.parse_args()
    new = harness["NEW"]
    sys.path.insert(0, str(new / "tests/models/qwen4exp"))
    import check_lora_prefix as probe

    bench.RESULTS = HERE / "short-read.jsonl"
    bench.LOGS = HERE / "logs/short-read"
    bench.LOGS.mkdir(parents=True, exist_ok=True)
    bench.note = note
    revision = subprocess.check_output(["git", "-C", str(new), "rev-parse", "HEAD"], text=True).strip()
    gpu = subprocess.check_output([bench.DEVICE, "--query-gpu=name,driver_version,power.limit,memory.total",
                                   "--format=csv,noheader"], text=True).strip()
    note("short_read_environment", revision=revision, gpu=gpu)
    signal.signal(signal.SIGTERM, lambda *_: signal.raise_signal(signal.SIGINT))
    with harness["dedicated_gpu"](args.suspend_server):
        run(probe)


if __name__ == "__main__":
    main()
