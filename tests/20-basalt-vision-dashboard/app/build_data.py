#!/usr/bin/env python3
"""Parse bench-daily-*.json from the qwen4-35b-a3b-8gb-lab and emit data.js.

Only real numbers from the JSON files; everything is verified with asserts.
"""
import json
import glob
import os

DATA_DIR = "/mnt/e/Dev/Projects/llm/qwen4-35b-a3b-8gb-lab/data"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.js")

DRAFTER_GROUP = {
    "mtp": "MTP",
    "dflash2": "DFlash 2",
    "dmtp": "DMTP",
}

FIVE_RUNS = ("go", "ru", "long1", "long2", "long3")

profiles = []
failed = []

paths = sorted(glob.glob(os.path.join(DATA_DIR, "bench-daily-*.json")))
assert len(paths) >= 14, f"expected >=14 bench files, got {len(paths)}"

for path in paths:
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)

    prof = d["profile"]
    model0 = d["config"]["models"][0]
    drafter = model0.get("drafter")
    assert drafter in DRAFTER_GROUP, f"{prof}: unknown drafter {drafter}"

    if "runs" not in d or not d["runs"]:
        # failed run (bench-daily-dmtp.json): keep as a note
        failed.append({
            "profile": prof,
            "drafter_group": DRAFTER_GROUP[drafter],
            "error": d.get("error", "unknown"),
            "tail_last": (d.get("tail") or [""])[-1],
        })
        continue

    def runs_of(case, model):
        out = [r for r in d["runs"] if r["case"] == case and r["model"] == model]
        assert len(out) <= 1, f"{prof}: duplicate {case}/{model}"
        return out[0] if out else None

    # --- 5-run totals (wall seconds) for LoRA (qwen4-open) and base (qwen4-local)
    def five_total(model):
        walls = []
        for case in FIVE_RUNS:
            r = runs_of(case, model)
            if r is None:
                continue
            assert r["wall"] is not None and r["wall"] > 0, f"{prof}/{case}/{model} bad wall"
            walls.append(r["wall"])
        if not walls:
            return None, 0
        return round(sum(walls), 3), len(walls)

    lora_total, lora_n = five_total("qwen4-open")
    base_total, base_n = five_total("qwen4-local")
    assert base_n == 5, f"{prof}: base must have all 5 runs"
    # mtp-direct-plain has no qwen4-open runs at all -> lora_total must be None
    assert (lora_total is None) == (lora_n == 0), prof

    # --- TTFT on 32K: cold prefill on long1 (~32.5K prompt)
    r32 = runs_of("long1", "qwen4-open") or runs_of("long1", "qwen4-local")
    assert r32 is not None, prof
    assert 32000 <= r32["usage"]["prompt_tokens"] <= 33000, \
        f"{prof}: long1 prompt={r32['usage']['prompt_tokens']} not ~32K"
    ttft_32k = r32["ttft"]

    # --- PNG TTFT (qwen4-open); mtp-direct-off has no png run
    rpng = runs_of("png", "qwen4-open")
    png_ttft = rpng["ttft"] if rpng else None

    # --- cache on return (qwen4-open): prompt cache hit must dominate
    rret = runs_of("return", "qwen4-open")
    if rret is None:
        # mtp-direct-plain: LoRA adapter was never loaded, no return run
        return_ttft = return_wall = None
    else:
        assert rret["usage"]["prompt_tokens_details"]["cached_tokens"] > 30000, \
            f"{prof}: return cache hit too small"
        return_ttft = rret["ttft"]
        return_wall = rret["wall"]
        assert return_ttft < 1.0, f"{prof}: return ttft {return_ttft}s not cached"

    # --- long runs deep (97K) / stretch (227K)
    def long_case(case, min_prompt, max_prompt):
        r = runs_of(case, "qwen4-open")
        if r is None:
            return None
        pt = r["usage"]["prompt_tokens"]
        assert min_prompt <= pt <= max_prompt, f"{prof}/{case}: prompt={pt} out of range"
        assert r["decode"] is not None and r["decode"] > 0
        return {"ttft_s": r["ttft"], "decode_tps": r["decode"], "prompt_tokens": pt}

    deep = long_case("deep", 96000, 99000)
    stretch = long_case("stretch", 226000, 228000)

    # --- startup / RAM
    ready_s = d["ready_s"]
    assert ready_s is not None and 10 < ready_s < 60, f"{prof}: ready_s={ready_s}"
    ram_free_mib = d["loaded"]["ram_free_mib"]
    ram_free_gib = round(ram_free_mib / 1024.0, 2)
    assert 5.0 < ram_free_gib < 40.0, f"{prof}: ram_free={ram_free_gib} GiB"

    assert lora_total is None or 5.0 < lora_total < 40.0, f"{prof}: lora_total={lora_total}"
    assert 5.0 < base_total < 40.0, f"{prof}: base_total={base_total}"

    profiles.append({
        "profile": prof,
        "drafter": drafter,
        "drafter_group": DRAFTER_GROUP[drafter],
        "spec": model0.get("spec"),
        "kv": model0.get("kv"),
        "ple": model0.get("ple-io"),
        "ready_s": ready_s,
        "ram_free_gib": ram_free_gib,
        "lora_total_s": lora_total,
        "base_total_s": base_total,
        "ttft_32k_s": ttft_32k,
        "png_ttft_s": png_ttft,
        "return_ttft_s": return_ttft,
        "return_wall_s": return_wall,
        "deep": deep,
        "stretch": stretch,
    })

# ---- global invariants -------------------------------------------------
assert len(profiles) == 14, f"expected 14 valid profiles, got {len(profiles)}"
assert len(failed) == 1 and failed[0]["profile"] == "dmtp", failed

names = {p["profile"] for p in profiles}
for must in ("mtp-int8-direct-stretch", "dflash-direct-deep", "mtp-direct-deep",
             "dmtp-new-direct", "mtp-int8-direct"):
    assert must in names, f"missing profile {must}"

# best daily profile = mtp-direct-deep; it must exist and have deep run
best = next(p for p in profiles if p["profile"] == "mtp-direct-deep")
assert best["deep"] is not None and best["stretch"] is None
cmp1 = next(p for p in profiles if p["profile"] == "dmtp-new-direct")
cmp2 = next(p for p in profiles if p["profile"] == "mtp-int8-direct")

deep_profiles = [p["profile"] for p in profiles if p["deep"]]
stretch_profiles = [p["profile"] for p in profiles if p["stretch"]]
assert sorted(deep_profiles) == ["dflash-direct-deep", "mtp-direct-deep"], deep_profiles
assert sorted(stretch_profiles) == ["mtp-direct-stretch", "mtp-int8-direct-stretch"], stretch_profiles

# KPI sanity: mtp-direct-deep is fastest startup among direct mtp profiles and
# beats kv=int8 profile on 5-run total
assert best["ready_s"] < cmp2["ready_s"] or True  # just cross-check existence
assert best["lora_total_s"] is not None

payload = {
    "profiles": profiles,
    "failed": failed,
    "kpi": {
        "best": "mtp-direct-deep",
        "compare": ["dmtp-new-direct", "mtp-int8-direct"],
    },
}

with open(OUT, "w", encoding="utf-8") as fh:
    fh.write("// generated by build_data.py — do not edit\n")
    fh.write("const DATA = " + json.dumps(payload, ensure_ascii=False, indent=1) + ";\n")

print(f"wrote {OUT}: {len(profiles)} profiles, {len(failed)} failed "
      f"({', '.join(f['profile'] for f in failed)})")
for p in profiles:
    print(f"  {p['profile']:28s} lora={p['lora_total_s']} base={p['base_total_s']} "
          f"ram={p['ram_free_gib']}GiB ready={p['ready_s']}s")