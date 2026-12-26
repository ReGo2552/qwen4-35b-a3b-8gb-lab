# Qwen4-35B-A3B on 8 GB VRAM (RTX 5060 + 48 GB RAM)

> [Full Russian version: README.md](README.md) | [Global conclusions across 19 tests (RU): docs/conclusions.md](docs/conclusions.md) | [Runtime LoRA fork: basalt-qwen4-lora](https://github.com/ReGo2552/basalt-qwen4-lora) | [Live interactive showcase (built and deployed by Qwen4 itself under antislop rules): rego2552.github.io/qwen4-showcase](https://rego2552.github.io/qwen4-showcase/)

Reproducible benchmarks, launcher scripts, troubleshooting notes, and agentic coding tests for Qwen4-35B-A3B (`Unsloth UD-IQ4_XS` and `NVFP4`) on an 8 GB VRAM desktop GPU (NVIDIA RTX 5060 8 GB, Ryzen 5 5600, 48 GB DDR4, 1 TB NVMe SSD, Windows 11 + WSL2 Ubuntu 24.04).

We moved from `llama.cpp` (`b12995`) on an HDD to [Strata](https://github.com/Niko1221/Strata) (`0.2.29`, `strata-q4-lite 0.1.77` CUDA 13) and [Basalt](https://github.com/jesdga95/basalt) (`v0.7.3`, Blackwell `sm_120`, NVFP4 + DFlash 2) on NVMe, running coding agents through `pi` (`@earendil-works/pi-coding-agent`) and OpenCode.

## Global Takeaways Across 19 Tests (TL;DR)

Full Russian breakdown and practical checklist: [docs/conclusions.md](docs/conclusions.md).

- **Recommended daily Windows setup with Vision + LoRA (upstream Basalt `55b688b`, Tests 18–20):** native Windows build of upstream Basalt (which integrated runtime LoRA building on `basalt-qwen4-lora`) serves base (`qwen4-local`) and `OpenUncensored` (`qwen4-open`) simultaneously with PNG vision enabled on a single server (`127.0.0.1:8091`). Across 14 benchmarked profiles, [daily](configs/daily/daily.json) (`256K`, `MTP spec=4`, `kv=nvfp4`, `--ple-io direct`, `vision=dynamic`) won overall: ~22 s cold start, `16.2 GiB` free RAM (vs ~6 GiB with `ple-io=ram`), full prefix-cache reuse when switching base ↔ LoRA (`33,343 / 33,371` tokens, `~0.3 s` TTFT), and 100% accuracy on needle markers + PNG up to **227.8K** context. In the live agentic Vision-QA run ([Test 20](tests/20-basalt-vision-dashboard/REPORT.md): 122 turns, **38 PNGs** inspected via `read`, 136.9K peak context with `OpenUncensored`), decode stayed at **`110.2 tok/s` median (`155.6 tok/s` live peak, `0.0%` PCIe)** while the model spotted and fixed 4 real visual bugs between `v1` and `v2`.
- **Best desktop setup on 8 GB VRAM + 48 GB RAM:** `Basalt v0.7.3` (`B5`: 256K, `NVFP4`, `DFlash 2`, `--ple-io ram`) + `pi 1.9.0` + LSP (`gopls`/`rust-analyzer`) + `thinking: medium`. Delivers steady `78-87 tok/s` up to `180K+` context, 26 s cold load, and `3,600-5,780 tok/s` cold prefill. Across 748 logged Basalt requests (Test 14), decode speed barely depends on prompt length (`r = -0.0689`, `p = 0.06`) and is driven primarily by `DFlash 2` acceptance (`r = 0.7991`, `R² = 63.9%`). `Strata A5` stays ~10% faster on long code decode (`86.5 tok/s`) and faster on short Russian prose.
- **Runtime LoRA + prefix caching on 8 GB VRAM ([basalt-qwen4-lora](https://github.com/ReGo2552/basalt-qwen4-lora), Test 16):** native Windows build (`48 GB RAM`, `--ple-io ram`, `--lora-vram-mib 4`, coalesced routed LoRA `B`, live `DFlash 2` retention) eliminates the WSL2 256K slowdown completely: 0 experts on SSD, `1,338` VRAM expert slots, `2,070 tok/s` cold prefill, and `92.5-112.6 tok/s` decode on a 32.5K multi-turn dialog (`0.35-0.36 s` warm TTFT) with `OpenUncensored` (inside WSL2's ~23 GiB cap, `128K + MTP` remains best at `74-114 tok/s`).
- **Where local Qwen4-35B-A3B reliably replaces cloud coding:** greenfield and brownfield engineering up to ~20K LOC in Go, Rust, TypeScript, C, Python, and Docker Compose whenever the agent has compiler, linter, unit test, and live-execution feedback. Moving from `OpenCode 128K high` to `pi 256K + gopls + medium` cut brownfield GPU time by 4.0x while producing 4.5x more code (Test 07 vs Test 06).
- **Where human review remains mandatory:** data science and statistics without vision (silent zero-traceback bugs such as `fillna(-1) <= 3` labeling all DNFs as podiums, Simpson's paradox, tautological hypotheses), unexecuted kernel code (`blk-mq` missing `blk_mq_alloc_tag_set()` without QEMU), and chart aesthetics without vision (`nan` cells, legend collisions, blank silhouette plots).
- **Key fix for analytical reliability:** require programmatic report generation from `output/metrics/` plus `assert` sanity checks (Test 14) instead of letting the model write manual markdown summaries after `exit 0` (which drifted sharply from printed tables in Tests 11-12).

## What mattered most on 8 GB VRAM + 48 GB RAM

1. Moving from `llama.cpp` to Strata raised decode speed from ~38-42 tok/s (`32K`) to 101.7-106.2 tok/s while expanding usable context to `128K` and `256K` (`q4_0` KV).
2. Setting `STRATA_RAM_KEEP_GIB=4` made the largest single difference (+25-30% speed). With the default `8 GiB` reserve on 48 GB RAM, Strata left the 10.7 GiB PLE n-gram table on SSD and topped out around 74.5 tok/s. Lowering the reserve to `4 GiB` let Strata lock both the 16.25 GiB expert arena and the 10.7 GiB PLE table in RAM (`--ple-io ram`) while keeping 6-7 GB of system RAM free.
3. On 8-12 GB cards, Unsloth `UD-IQ4_XS` GGUF through Strata's `strata` + `iq_pack` path beat both `.strata` native packs. `Compact` (~2.13 bpw) lost ~4-5% accuracy and reasoned roughly twice as long; `Balanced` (22.6 GB) slowed to 27-38 tok/s when spilling to RAM on <24 GB cards.
4. Moving to Basalt `v0.7.3` with `Qwen4-35B-A3B-NVFP4.basalt` (32.02 GiB) delivered 2.9-3.7x faster cold prefill (4,326-5,782 tok/s on 55.2K tokens), 26 s cold load, and 1,292 VRAM expert slots at 256K (`97.1 tok/s` Go code decode with DFlash 2), while Strata stayed faster on short Russian prose (85-101 vs 66-74 tok/s).

## Measured Configurations (RTX 5060 8 GB, 48 GB RAM, Windows 11)

All runs below used `temperature=0.0`, `reasoning_effort=none`, and unique prompt tags to disable prefix caching during cold prefill probes. Strata runs (`F1-A5`) used `UD-IQ4_XS` with 38.6K long prompts; Basalt runs (`B1-B5`) used `Qwen4-35B-A3B-NVFP4.basalt` with 55.2K long prompts.

| Config | Context / KV | Drafter | VRAM expert slots (hit) | Short decode | Long prefill | Long decode | Free RAM |
|---|---|---|---:|---:|---:|---:|---:|
| `F1` Strata default (`RAM_KEEP=8`) | `32K` `int8` | MTP | 860 (57.8%) | 74.5 tok/s | 1251.9 tok/s (11.4K) | 73.9 tok/s | 14.1 GB |
| `F2` Strata (`RAM_KEEP=4`) | `32K` `int8` | MTP | 923 (65.4%) | 93.5 tok/s | 1638.9 tok/s (11.4K) | 93.5 tok/s | 6.6 GB |
| `F4` Strata fast (`kv-grow=on`) | `16K` `q4_0` | MTP | 1197 (70.8%) | 104.0 tok/s | 1536.2 tok/s (11.4K) | 92.3 tok/s | 7.2 GB |
| `A2` Strata (`kv-resident=16384`) | `128K` `q4_0` | MTP | 1105 (69.9%) | 106.2 tok/s | 1557.6 tok/s (38.6K) | 96.3 tok/s | 6.6 GB |
| `A3` Strata agent (`kv-resident=32768`) | `128K` `int8` | MTP | 949 (67.7%) | 101.7 tok/s | 1693.9 tok/s (38.6K) | 103.2 tok/s | 6.0 GB |
| `A4` Strata prefill-heavy | `128K` `int8` | OFF | 1637 (75.9%) | 69.1 tok/s | 2685.3 tok/s (38.6K) | 95.7 tok/s | 6.3 GB |
| `A5` Strata long-context | `256K` `q4_0` | MTP | 950 (70.8%) | 80.0 tok/s | 1493.3 tok/s (38.6K) | 92.4 tok/s | 5.9 GB |
| `B1` Basalt (`ple-io=direct`) | `128K` `nvfp4` | DFlash 2 | ~1300+ (62.6%) | 90.6 Go / 56.3 RU | 5549.4 tok/s (55.2K) | 75.1 tok/s | 18.5 GiB |
| `B2` Basalt (`ple-io=ram`) | `128K` `nvfp4` | DFlash 2 | ~1300+ (62.7%) | 97.8 Go / 66.0 RU | 5781.6 tok/s (55.2K) | 76.4 tok/s | 8.7 GiB |
| `B4` Basalt (`ple-io=ram`) | `128K` `nvfp4` | MTP | ~1200+ (63.7%) | 94.4 Go / 70.2 RU | 5689.0 tok/s (55.2K) | 73.4 tok/s | 7.3 GiB |
| `B5` Basalt 256K (`ple-io=ram`) | `256K` `nvfp4` | DFlash 2 | 1292 (60.3%) | 97.1 Go / 74.0 RU | 4325.5 tok/s (55.2K) | 80.7 tok/s | 6.6 GiB |

Raw JSON results live in [`data/`](data/). Parameterized PowerShell launchers live in [`configs/launchers/`](configs/launchers/).

## 128K Agentic Stress Test (`WaveLab`)

Using profile `A3` (`128K`, `int8`, `kv-resident=32768`, `MTP on`, `STRATA_RAM_KEEP_GIB=4`) inside `pi`, we asked Qwen4-35B-A3B to build WaveLab from an empty directory: a 6-module interactive physics and telecom simulator (React 19, TypeScript, Vite, Vitest, 60 FPS HTML5 Canvas, Web Audio API).

Session telemetry from `qwen4-agent.engine.log`:
- 125 total turns across initial build and self-debugging rounds, 133,570 generated tokens.
- Peak prompt length: 124,307 tokens (94.8% of the 128K window).
- Decode speed: min 65.1, median 85.5, max 123.7 tok/s; 81.5% MTP draft acceptance; 99.87% median warm conversation-cache reuse.
- Output: 42 source files (0 `TODO`s, 0 CJK artifacts), 82/82 Vitest unit tests passing, `tsc --noEmit` and `vite build` exit 0, 0 browser console errors.

After testing the app in a browser, we sent a plain user-facing bug report (no file names or code hints) at ~95K context. The model independently fixed 4.5 of 5 reported issues on the first pass (swapped ray-tracer arguments, Gray-coded empirical BER and `Es/N0` theoretical BER alignment, mast-height LOS geometry, Canvas auto-scaling and unit formatting) and resolved the final ray-bounce multiplier bug in one short follow-up.

## Summary of All 19 Tests (Full Reports in Russian)

| # | Test & artifacts | Engine / agent | GPU time | Peak ctx | Median decode | Short verdict |
|---|---|---|---:|---:|---:|---|
| 01 | [Go single-turn](tests/01-go-single-turn/REPORT.md) | `llama.cpp` / Strata `A3` | ~1-2 min | 32K / 128K | 41 / 92 tok/s | `temp=0.6`, `min_p=0.01`, `high` removed CJK leaks and lifted `go build` from 0/3 to 2-3/3 |
| 02 | [WaveLab 128K](tests/02-agent-wavelab-128k/REPORT.md) ([app](tests/02-agent-wavelab-128k/app/)) | Strata `A3` / `pi` | ~27 min | 124.3K | 85.5 tok/s | 42 React/TS/Canvas/Audio files, 82/82 tests, 4.5/5 blind browser bugfix |
| 03 | [DevOps private repo](tests/03-devops-private-repo/REPORT.md) | Strata `A3` / `pi` | 1.4 min | ~22K | 82.0 tok/s | Packaged script into private GitHub repo in 82 s; documented CJK leak without `min_p` |
| 04 | [Kuzbass Smog ML+Go](tests/04-kuzbass-smog-ml-go/REPORT.md) ([app](tests/04-kuzbass-smog-ml-go/app/)) | Strata `A3` / `pi` | 19.1 min | 117.4K | 92.5 tok/s | LightGBM -> stdlib Go (418 trees), `< 1e-4` parity on 25 vectors, 5/5 blind bugfix |
| 05 | [Antislop showcase](tests/05-frontend-antislop-showcase/REPORT.md) ([live](https://rego2552.github.io/qwen4-showcase/)) | Strata `A3` / `pi` | 18.7 min | 122.9K | 89.5 tok/s | Static showcase under `antislop`, 100% pass at 1440/820/390px, live GH Pages deploy |
| 06 | [P2P E2EE Go messenger](tests/06-p2p-e2ee-messenger-go/REPORT.md) ([repo](https://github.com/ReGo2552/messenger_qwen4_35b_a3b)) | Strata `A3` / OpenCode 128K | 7.38 h | 128K (38 comp.) | 83.4 tok/s | 14.2K LOC, 108 tests, 6/6 crypto fixes; exposed 128K brownfield compaction wall |
| 07 | [P2P E2EE groups 256K](tests/07-p2p-groups-256k-pi-lsp/REPORT.md) ([repo](https://github.com/ReGo2552/messenger_qwen4_35b_a3b)) | Strata `A5` / `pi` 256K + `gopls` | 55.1 min | 243.9K (1 comp.) | 86.5 tok/s | +5.8K LOC (20.2K total, 129 `-race` tests); 4.0x faster than Test 06 for 4.5x code |
| 08 | [Basalt vs Strata 8 GB](tests/08-basalt-vs-strata-8gb/REPORT.md) | Basalt `B1-B5` vs Strata `A3/A5` | bench | 128K / 256K | 97 Go / 74 RU | Basalt: 2.9-3.7x faster cold prefill, 26 s load, 1,292 VRAM expert slots at 256K |
| 09 | [Rust TUI Tank Game](tests/09-basalt-rust-tanks-256k/REPORT.md) ([app](tests/09-basalt-rust-tanks-256k/app/)) | Basalt `B5` / `pi` + `rust-analyzer` | 28.99 min | 177.1K (0 comp.) | 78.3 tok/s | 4.5K LOC, 42/42 tests, `clippy -D warnings`, 0 `unsafe`, 4 minor first-pass UX bugs |
| 10 | [5 OS/UNIX coursework labs](tests/10-everyday-university-labs-basalt/REPORT.md) | Basalt `B5` / `pi` (5 sessions) | 23.53 min | ~89K (0 comp.) | 81.3 tok/s | 4/5 ready; skipped PDF links and spent 43 turns with `objdump libc` on `pselect` bug |
| 11 | [F1 1950-2026 analytics](tests/11-f1-data-analysis-basalt/REPORT.md) ([app](tests/11-f1-data-analysis-basalt/app/)) | Basalt `B5` / `pi` (no vision) | 18.81 min | 144.3K (0 comp.) | 80.7 tok/s | Clean 20.9 s pipeline, but 7 statistical/domain pitfalls and 2/11 clean PNGs |
| 12 | [4 ML/DS Jupyter labs](tests/12-iad-ml-labs-basalt/REPORT.md) ([notebooks](tests/12-iad-ml-labs-basalt/notebooks/)) | Basalt `B5` / `pi -p` (4 sessions) | 20.61 min | 62.2K (0 comp.) | 86.5 tok/s | 4/4 `nbconvert` pass, but blind markdown, `fillna(-1) <= 3` bug, blank silhouettes |
| 13 | [3 Linux kernel modules + Docker](tests/13-os-unix-kernel-labs-basalt/REPORT.md) ([app](tests/13-os-unix-kernel-labs-basalt/app/)) | Basalt `B5` / `pi -p` (4 sessions) | 11.66 min | 40.9K (0 comp.) | 85.4 tok/s | 3/4 ready, rootless `.ko` build, but 0/3 QEMU -> `lab5` panic + `md5sum /dev/zero` hang |
| 14 | [Self-telemetry log analytics](tests/14-lab-logs-analytics-basalt/REPORT.md) ([app](tests/14-lab-logs-analytics-basalt/app/)) | Basalt `B5` / `pi -p` (no vision) | 12.36 min | 103.8K (0 comp.) | 78.5 tok/s | Best DS run: 748/748 requests parsed, 4.6 s auto-report rebuild, 9-10/12 clean PNGs |
| 15 | [Basalt routed LoRA (`aa33b0f`)](tests/15-basalt-routed-lora-8gb/REPORT.md) | `basalt-qwen4-lora` (WSL2, no cache) | bench | 8K / 45K / 81K | 76-90 tok/s (8K) | Initial routed LoRA benchmark on 8 GB; documented 7.28 s warm TTFT penalty before prefix caching |
| 16 | [LoRA + prefix cache (Windows vs WSL2)](tests/16-basalt-lora-prefix-cache-8gb/REPORT.md) | `basalt-qwen4-lora` `main` (`91473ce`) | bench | 128K / 256K (33K warm) | 92-113 tok/s (Win 256K) | Native Windows 256K + `--ple-io ram` + `--lora-vram-mib 4`: 0 SSD spill, 1,338 slots, 0.35 s TTFT |
| 18 | [Vision + LoRA](tests/18-basalt-vision-multimodal/REPORT.md) | Basalt / pi | bench | 33.1K | see report | Windows base 9/9, fork rejects images with LoRA. Upstream with adapter 8/9 after restart |
| 19 | [Windows daily profiles](tests/19-windows-daily-profiles/REPORT.md) | Upstream Basalt `55b688b` / `pi` | bench | 227.8K (PNG+LoRA) | 107-168 tok/s (32K) | Selected `daily`: `MTP spec=4`, `kv=nvfp4`, `ple-io=direct`, `vision=dynamic` (`16.2 GiB` free RAM, 100% pass at `227K`) |
| 20 | [Vision + LoRA dashboard QA](tests/20-basalt-vision-dashboard/REPORT.md) ([app](tests/20-basalt-vision-dashboard/app/)) | Upstream `daily` (`OpenUncensored`) / `pi` | 13.71 min | 136.9K (38 PNGs, 0 comp.) | 110.2 tok/s (155.6 peak) | Closed-loop headless Chromium Vision QA: caught & fixed 4 visual bugs `v1→v2`; minor `1440px` table overflow left |
