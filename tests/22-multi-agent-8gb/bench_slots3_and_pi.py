"""Test 22 (Part 3): Complete slots=3 measurement + Real Parallel pi 1.9.0 Coding (1 vs 2 vs 3 vs 4 workers) + Builder/Reviewer Duo.

1. Runs slots=3 using bench_slots helpers and merges into data/bench-test22-max-slots-8gb.json
   so the 1 -> 2 -> 3 -> 4 -> 6 -> 8 scaling curve has zero gaps.
2. Starts clean base slots=4 (qwen4-local, 256K, MTP spec=4, kv=nvfp4, ple-io=direct,
   vision=dynamic, temp=0.6, min_p=0.01, prompt-cache=8).
3. Runs 6 real Go coding tasks from qwen4-pi-lora/tasks/eval using real pi 1.9.0 agents
   in WSL2 (-mode local, go test -race verify.sh) at workers = 1, 2, 3, 4, measuring
   true end-to-end wall-clock speedup, Pass@1, turns, VRAM, and free RAM.
4. Runs a practical Builder + Adversarial Reviewer duo on a subtle Python analytics/window
   module, grading v1 (single agent) vs v2 (after second-agent adversarial review).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import requests

HERE = Path(__file__).resolve().parent
LAB_ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import bench_slots as bs  # noqa: E402

OUT_SLOTS_JSON = LAB_ROOT / "data" / "bench-test22-max-slots-8gb.json"
OUT_PI_JSON = LAB_ROOT / "data" / "bench-test22e-parallel-pi.json"

PI_TASKS = [
    "go_conc_0004",
    "go_conc_0015",
    "go_std_0001",
    "go_std_0003",
    "go_std_0018",
    "go_std_0026",
]


def run_slots3_fill() -> dict[str, Any]:
    print("\n================ GAP-FILL: SLOTS = 3 ================", flush=True)
    bs.stop_all_basalt()
    cfg_path = bs.make_config(3)
    log_path = bs.LOG_DIR / "slots-3.log"
    entry: dict[str, Any] = {"slots": 3, "prompt_cache": 8}
    try:
        _, load_s, health = bs.start_server(cfg_path, log_path)
        entry["load_s"] = load_s
        entry["health"] = health
        entry["vram_idle"] = bs.gpu_vram_mib()
        entry["free_ram_gib_idle"] = bs.free_ram_gib()
        print(
            f"  Loaded in {load_s}s | total_slots={health.get('total_slots')} | "
            f"VRAM={entry['vram_idle'].get('used_mib')} MiB | Free RAM={entry['free_ram_gib_idle']} GiB",
            flush=True,
        )
        solo = bs.run_parallel_short(1)
        entry["solo_short"] = solo
        print(f"  [solo N=1] agg={solo['aggregate_tps']} t/s | per={solo['per_agent_tps_avg']} t/s | wall={solo['wall_s']}s", flush=True)

        b3 = bs.run_parallel_short(3)
        entry["short_bursts"] = {"3": b3}
        print(
            f"  [short N=3] ok={b3['ok_count']}/3 | wall={b3['wall_s']}s | agg={b3['aggregate_tps']} t/s | "
            f"per={b3['per_agent_tps_min']}-{b3['per_agent_tps_max']} (avg {b3['per_agent_tps_avg']}) t/s | RAM={b3['free_ram_gib_after']} GiB",
            flush=True,
        )

        w3 = bs.run_warm_multi_agent(3)
        entry["warm_bursts"] = {"3": w3}
        print(
            f"  [warm16K N=3] ok={w3['ok_count']}/3 needle={w3['needles_ok']}/3 | cached={w3['cached_pct_avg']}% | "
            f"wall={w3['wall_s']}s | agg={w3['aggregate_tps']} t/s | per={w3['per_agent_tps_avg']} t/s | "
            f"VRAM={w3['vram_after'].get('used_mib')} MiB RAM={w3['free_ram_gib_after']} GiB",
            flush=True,
        )
    finally:
        bs.stop_all_basalt()
        entry["log_telemetry"] = bs.parse_log_telemetry(log_path)

    # Merge into bench-test22-max-slots-8gb.json in sorted slot order
    if OUT_SLOTS_JSON.exists():
        d = json.loads(OUT_SLOTS_JSON.read_text(encoding="utf-8"))
        d["configs"]["3"] = entry
        ordered = {k: d["configs"][k] for k in sorted(d["configs"].keys(), key=int)}
        d["configs"] = ordered
        d["slot_sweep"] = [int(k) for k in ordered.keys()]
        OUT_SLOTS_JSON.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"  Merged slots=3 into {OUT_SLOTS_JSON}", flush=True)
    return entry


def wsl_bash(script: str, timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["wsl", "-d", "Ubuntu-24.04", "--", "bash", "-s"],
        input=script.replace("\r\n", "\n").encode("utf-8"),
        capture_output=True,
        timeout=timeout,
    )


def prepare_wsl_pi_eval() -> None:
    tasks_str = " ".join(PI_TASKS)
    script = f"""set -euo pipefail
export PATH="/home/erik/.local/go/bin:/home/erik/.nvm/versions/node/v22.23.3/bin:$PATH"
export GOPROXY=off GOWORK=off GOTOOLCHAIN=local
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY
rm -rf /tmp/t22e-src /tmp/t22e-tasks /tmp/t22e-runs
mkdir -p /tmp/t22e-src /tmp/t22e-tasks /tmp/t22e-runs
cp /mnt/e/Dev/Projects/llm/qwen4-pi-lora/go.mod /tmp/t22e-src/
cp -r /mnt/e/Dev/Projects/llm/qwen4-pi-lora/harness /tmp/t22e-src/harness
cd /tmp/t22e-src
go build -o /tmp/t22e-pi-eval ./harness/cmd/pi-eval
for id in {tasks_str}; do
  cp -r "/mnt/e/Dev/Projects/llm/qwen4-pi-lora/tasks/eval/$id" "/tmp/t22e-tasks/$id"
done
/tmp/t22e-pi-eval run -tasks /tmp/t22e-tasks -mode local -verify-only -workers 3 -out /tmp/t22e-runs -name verify-check
"""
    r = wsl_bash(script, timeout=180)
    out = (r.stdout + r.stderr).decode("utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"prepare_wsl_pi_eval failed rc={r.returncode}:\n{out}")
    print("Prepared WSL /tmp/t22e-pi-eval + verified 6 eval Go tasks OK", flush=True)


def run_parallel_pi_workers(workers: int, log_path: Path) -> dict[str, Any]:
    run_name = f"w{workers}"
    lines_before = len(log_path.read_text(encoding="utf-8", errors="replace").splitlines()) if log_path.exists() else 0
    script = f"""set -euo pipefail
export PATH="/home/erik/.local/go/bin:/home/erik/.nvm/versions/node/v22.23.3/bin:$PATH"
export GOPROXY=off GOWORK=off GOTOOLCHAIN=local
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY
rm -rf /tmp/t22e-runs/{run_name}
/tmp/t22e-pi-eval run \
  -tasks /tmp/t22e-tasks \
  -mode local \
  -upstream http://127.0.0.1:8091 \
  -model qwen4-local \
  -thinking medium \
  -workers {workers} \
  -out /tmp/t22e-runs \
  -name {run_name}
echo "=== SUMMARY_JSON ==="
cat /tmp/t22e-runs/{run_name}/summary.json
echo ""
echo "=== RESULTS_JSONL ==="
cat /tmp/t22e-runs/{run_name}/results.jsonl
"""
    print(f"\n--- 22E Real Parallel pi 1.9.0: workers={workers} (6 Go tasks) ---", flush=True)
    t0 = time.perf_counter()
    r = wsl_bash(script, timeout=900)
    wall = round(time.perf_counter() - t0, 2)
    out = (r.stdout + r.stderr).decode("utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"pi-eval workers={workers} failed rc={r.returncode}:\n{out[-1200:]}")

    s_part = out.split("=== SUMMARY_JSON ===")[1].split("=== RESULTS_JSONL ===")[0].strip()
    r_part = out.split("=== RESULTS_JSONL ===")[1].strip()
    summary = json.loads(s_part)
    rows = [json.loads(ln) for ln in r_part.splitlines() if ln.strip()]
    for row in rows:
        if row.get("verify_output") and len(row["verify_output"]) > 300:
            row["verify_output"] = row["verify_output"][:300] + "..."

    # Log telemetry slice
    all_lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[lines_before:]
    hit_vals = [float(m.group(1)) for ln in all_lines for m in [re.search(r"hit=([\d.]+)%", ln)] if m]
    live_tot = [int(m.group(1)) for ln in all_lines for m in [re.search(r"\|\s*total\s+(\d+)t/s", ln)] if m]
    warns = [ln for ln in all_lines if any(k in ln.lower() for k in ("preempt", "ram low", "error:"))]

    tot_comp = sum(row.get("completion_tokens", 0) for row in rows)
    res = {
        "workers": workers,
        "wall_s": wall,
        "summary": summary,
        "total_completion_tokens": tot_comp,
        "effective_wall_tps": round(tot_comp / wall, 2) if wall else 0.0,
        "vram_after": bs.gpu_vram_mib(),
        "free_ram_gib_after": bs.free_ram_gib(),
        "live_total_tps_peak": max(live_tot) if live_tot else None,
        "hit_pct_avg": round(sum(hit_vals) / len(hit_vals), 1) if hit_vals else None,
        "warns_count": len(warns),
        "results": rows,
    }
    print(
        f"  [pi workers={workers}] pass={summary['passed_tasks']}/{summary['total_tasks']} | wall={wall}s | "
        f"tot_tg={tot_comp:,} | eff={res['effective_wall_tps']} t/s | peak_live={res['live_total_tps_peak']} t/s | "
        f"turns={summary['avg_turns']:.1f} | edit1st={summary['edit_first_try_rate']*100:.0f}% | "
        f"RAM={res['free_ram_gib_after']} GiB | warns={len(warns)}",
        flush=True,
    )
    return res


# -------------------- 22F: Practical Builder + Adversarial Reviewer Duo --------------------

HIDDEN_PY_TEST = r"""
rows_h2h = []
for i in range(10):
    rows_h2h.append({"race_id": i, "year": 2020, "team": "T1", "driver": "Fast", "pts": 10.0})
    rows_h2h.append({"race_id": i, "year": 2020, "team": "T1", "driver": "Slow", "pts": 2.0})
for i in range(10, 20):
    rows_h2h.append({"race_id": i, "year": 2021, "team": "T2", "driver": "Fast", "pts": 15.0})
    rows_h2h.append({"race_id": i, "year": 2021, "team": "T2", "driver": "Mid",  "pts": 15.0})
for i in range(20, 30):
    rows_h2h.append({"race_id": i, "year": 2022, "team": "T3", "driver": "Mid",  "pts": 12.0})
    rows_h2h.append({"race_id": i, "year": 2022, "team": "T3", "driver": "Slow", "pts": 4.0})
rows_h2h.append({"race_id": 99, "year": 2023, "team": "SoloT", "driver": "Lone", "pts": 25.0})

h2h = teammate_ratings(rows_h2h)
assert abs(h2h["Fast"]["raw"] - 4.0) < 1e-6, f"Fast raw={h2h['Fast']}"
assert abs(h2h["Slow"]["raw"] - (-8.0)) < 1e-6, f"Slow raw={h2h['Slow']}"
assert abs(h2h["Mid"]["raw"] - 4.0) < 1e-6, f"Mid raw={h2h['Mid']}"
assert h2h["Fast"]["adjusted"] > h2h["Slow"]["adjusted"] + 1.0, f"adj={h2h}"
assert h2h["Mid"]["adjusted"] > h2h["Slow"]["adjusted"] + 1.0, f"adj={h2h}"

mw = SlidingWindowMedian(window_sec=10.0)
mw.add(1.0, 100.0)
mw.add(2.0, 10.0)
mw.add(3.0, 20.0)
assert abs(mw.median(3.0) - 20.0) < 1e-6
assert abs(mw.median(11.0) - 15.0) < 1e-6, f"boundary bug: {mw.median(11.0)}"
mw.add(5.0, 30.0)
assert abs(mw.median(11.0) - 20.0) < 1e-6, f"out-of-order bug: {mw.median(11.0)}"
assert mw.median(100.0) is None
mw.add(8.0, 999.0)
assert abs(mw.median(5.0) - 20.0) < 1e-6, f"historical/future bug at ts=5.0: {mw.median(5.0)}"
print("ALL HIDDEN TESTS PASSED")
"""


def extract_py(text: str) -> str:
    m = re.search(r"```python\s*\n(.*?)```", text, flags=re.S | re.I)
    if m:
        return m.group(1).strip()
    m = re.search(r"```\s*\n(.*?)```", text, flags=re.S)
    if m:
        return m.group(1).strip()
    return text.strip()


def run_py(code: str, harness: str) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="t22f-") as td:
        p = Path(td) / "mod.py"
        p.write_text(code + "\n\n" + harness + "\n", encoding="utf-8")
        try:
            r = subprocess.run([sys.executable, str(p)], capture_output=True, text=True, timeout=20)
            if r.returncode == 0:
                return True, (r.stdout.strip() or "ok")
            return False, ((r.stderr or r.stdout).strip())[-500:]
        except subprocess.TimeoutExpired:
            return False, "timeout"


def call_llm(messages: list[dict[str, str]], max_tokens: int = 6144, effort: str = "medium") -> dict[str, Any]:
    s = requests.Session()
    s.trust_env = False
    body = {
        "model": "qwen4-local",
        "messages": messages,
        "temperature": 0.6,
        "top_p": 0.95,
        "top_k": 20,
        "min_p": 0.01,
        "reasoning_effort": effort,
        "max_tokens": max_tokens,
        "stream": False,
    }
    t0 = time.perf_counter()
    r = s.post("http://127.0.0.1:8091/v1/chat/completions", json=body, timeout=300)
    wall = round(time.perf_counter() - t0, 3)
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
    data = r.json()
    msg = data["choices"][0]["message"]
    usage = data.get("usage") or {}
    timings = data.get("timings") or {}
    return {
        "wall_s": wall,
        "content": (msg.get("content") or "").strip(),
        "prompt_tokens": usage.get("prompt_tokens", 0),
        "cached_tokens": (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0),
        "completion_tokens": usage.get("completion_tokens", 0),
        "decode_tps": round(float(timings.get("predicted_per_second") or 0.0), 2),
        "prompt_ms": round(float(timings.get("prompt_ms") or 0.0), 1),
    }


def run_builder_reviewer_duo() -> dict[str, Any]:
    print("\n--- 22F Practical Builder + Adversarial Reviewer Duo ---", flush=True)
    spec = (
        "Write a pure-Python (stdlib only) module with two exports inside a single ```python``` block:\n"
        "1. `teammate_ratings(rows)` where each row is `{'race_id': int, 'year': int, 'team': str, 'driver': str, 'pts': float}`.\n"
        "   - Group by `(year, team)`, form unordered pairs of distinct drivers sharing >=1 `race_id`.\n"
        "   - For each driver with >=1 teammate pair, compute `raw`: shared-race-weighted average of `(pts_d - pts_teammate)`.\n"
        "   - Compute `adjusted`: teammate-strength-adjusted rating (ridge/least-squares `pts_a - pts_b ≈ r_a - r_b`, mean 0).\n"
        "   - Return `{driver: {'raw': float, 'adjusted': float}}`.\n"
        "2. `SlidingWindowMedian(window_sec: float)`:\n"
        "   - `add(ts: float, value: float) -> None`: records `(ts, value)` (timestamps may arrive OUT OF ORDER).\n"
        "   - `median(ts: float) -> float | None`: exact median of all recorded points with `ts - window_sec < t <= ts` "
        "(strictly > `ts - window_sec`, <= `ts`, never leaking future points `t > ts`, and NEVER deleting older points needed if `median()` is later called with an earlier `ts`). Returns `None` if empty."
    )
    hist_b = [
        {"role": "system", "content": "You are Builder Agent. Write clean stdlib-only Python inside one ```python``` block."},
        {"role": "user", "content": spec + "\nOutput ONLY the single ```python``` block."},
    ]
    hist_r = [
        {"role": "system", "content": (
            "You are Adversarial Reviewer Agent. Inspect Builder's Python code for subtle edge-case bugs "
            "(sign inversion, `<` vs `<=` boundary, out-of-order inserts, destructive pruning breaking past queries, empty window). "
            "Output a concise bullet list of findings followed by ONE ```python``` test script that will be appended below Builder's code and run."
        )},
    ]

    b1 = call_llm(hist_b, max_tokens=6144)
    hist_b.append({"role": "assistant", "content": b1["content"]})
    code_v1 = extract_py(b1["content"])
    ok_v1, det_v1 = run_py(code_v1, HIDDEN_PY_TEST)
    print(f"  [builder_v1 ] hidden_pass={ok_v1} wall={b1['wall_s']}s {b1['decode_tps']} t/s | {det_v1[:90]}", flush=True)

    hist_r.append({"role": "user", "content": f"Spec:\n{spec}\n\nCode:\n```python\n{code_v1}\n```"})
    r1 = call_llm(hist_r, max_tokens=4096)
    hist_r.append({"role": "assistant", "content": r1["content"]})
    rev_tests = extract_py(r1["content"])
    rev_ok1, rev_out1 = run_py(code_v1, rev_tests)
    print(f"  [reviewer_v1] rev_tests_pass_on_v1={rev_ok1} wall={r1['wall_s']}s {r1['decode_tps']} t/s | {rev_out1[:90]}", flush=True)

    hist_b.append({
        "role": "user",
        "content": (
            f"Reviewer inspected your code and ran adversarial tests (pass={rev_ok1}).\n"
            f"Review notes:\n{r1['content']}\n\nTest output:\n{rev_out1}\n\n"
            f"Fix any real issues and output ONLY the final ```python``` block."
        ),
    })
    b2 = call_llm(hist_b, max_tokens=6144)
    hist_b.append({"role": "assistant", "content": b2["content"]})
    code_v2 = extract_py(b2["content"])
    ok_v2, det_v2 = run_py(code_v2, HIDDEN_PY_TEST)
    rev_ok2, rev_out2 = run_py(code_v2, rev_tests)
    print(
        f"  [builder_v2 ] cached={b2['cached_tokens']}/{b2['prompt_tokens']} hidden_pass={ok_v2} "
        f"rev_pass={rev_ok2} wall={b2['wall_s']}s {b2['decode_tps']} t/s | {det_v2[:90]}",
        flush=True,
    )

    hist_r.append({
        "role": "user",
        "content": f"Builder updated code (your tests now pass={rev_ok2}: {rev_out2[:200]}):\n```python\n{code_v2}\n```\nGive a 3-line APPROVE/REJECT sign-off.",
    })
    r2 = call_llm(hist_r, max_tokens=512, effort="low")
    print(f"  [reviewer_v2] cached={r2['cached_tokens']}/{r2['prompt_tokens']} wall={r2['wall_s']}s {r2['decode_tps']} t/s", flush=True)

    return {
        "v1_hidden_pass": ok_v1,
        "v1_hidden_detail": det_v1,
        "reviewer_caught_on_v1": not rev_ok1,
        "v2_hidden_pass": ok_v2,
        "v2_hidden_detail": det_v2,
        "v2_reviewer_pass": rev_ok2,
        "turns": [
            {"step": "builder_v1", **{k: v for k, v in b1.items() if k != "content"}},
            {"step": "reviewer_v1", **{k: v for k, v in r1.items() if k != "content"}},
            {"step": "builder_v2", **{k: v for k, v in b2.items() if k != "content"}},
            {"step": "reviewer_v2", **{k: v for k, v in r2.items() if k != "content"}, "verdict": r2["content"]},
        ],
    }


def main() -> None:
    report: dict[str, Any] = {"pi_tasks": PI_TASKS, "workers_runs": {}}

    def save() -> None:
        OUT_PI_JSON.parent.mkdir(parents=True, exist_ok=True)
        OUT_PI_JSON.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    try:
        # 1. Fill slots=3 gap
        report["slots_3_fill"] = run_slots3_fill()
        save()

        # 2. Prepare WSL pi-eval on native ext4
        prepare_wsl_pi_eval()

        # 3. Start slots=4 clean base server for 22E (parallel pi 1/2/3/4) + 22F (Builder/Reviewer duo)
        bs.stop_all_basalt()
        cfg4 = bs.make_config(4)
        log4 = bs.LOG_DIR / "pi-parallel-slots4.log"
        _, load_s, health = bs.start_server(cfg4, log4)
        print(f"\nStarted slots=4 server for 22E/22F in {load_s}s | VRAM={bs.gpu_vram_mib()} | RAM={bs.free_ram_gib()} GiB", flush=True)
        report["server_slots4"] = {"load_s": load_s, "health": health, "vram_idle": bs.gpu_vram_mib(), "free_ram_idle": bs.free_ram_gib()}
        save()

        # Run real pi 1.9.0 with workers = 1, 2, 3, 4 on the exact same 6 Go tasks!
        for w in [1, 2, 3, 4]:
            report["workers_runs"][str(w)] = run_parallel_pi_workers(w, log4)
            save()

        # Compute speedups vs workers=1
        w1_wall = report["workers_runs"]["1"]["wall_s"]
        print("\n================ 22E PARALLEL PI 1.9.0 SUMMARY ================", flush=True)
        for w in [1, 2, 3, 4]:
            rr = report["workers_runs"][str(w)]
            sp = round(w1_wall / rr["wall_s"], 2) if rr["wall_s"] else 0.0
            rr["speedup_vs_w1"] = sp
            s = rr["summary"]
            print(
                f"workers={w} | pass={s['passed_tasks']}/{s['total_tasks']} | wall={rr['wall_s']:6.1f}s ({sp:.2f}x) | "
                f"eff={rr['effective_wall_tps']:5.1f} t/s | peak_live={rr['live_total_tps_peak']} t/s | "
                f"turns={s['avg_turns']:.1f} | RAM={rr['free_ram_gib_after']} GiB | warns={rr['warns_count']}",
                flush=True,
            )
        save()

        # 4. Practical Builder + Adversarial Reviewer Duo
        report["builder_reviewer_duo"] = run_builder_reviewer_duo()
        save()
    finally:
        bs.stop_all_basalt()
        try:
            wsl_bash("rm -rf /tmp/t22e-pi-eval /tmp/t22e-src /tmp/t22e-tasks /tmp/t22e-runs", timeout=30)
        except Exception:
            pass

    print(f"\nALL 22E/22F COMPLETE -> {OUT_PI_JSON}", flush=True)


if __name__ == "__main__":
    main()
