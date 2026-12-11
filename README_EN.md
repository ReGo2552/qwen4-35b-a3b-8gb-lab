# Qwen4-35B-A3B on 8 GB VRAM (RTX 5060 + 48 GB RAM)

> [Full Russian version: README.md](README.md) | [Live interactive showcase (built and deployed by Qwen4 itself under antislop rules): rego2552.github.io/qwen4-showcase](https://rego2552.github.io/qwen4-showcase/)

Reproducible benchmarks, launcher scripts, troubleshooting notes, and agentic coding tests for Qwen4-35B-A3B (`Unsloth UD-IQ4_XS` and `NVFP4`) on an 8 GB VRAM desktop GPU (NVIDIA RTX 5060 8 GB, Ryzen 5 5600, 48 GB DDR4, 1 TB NVMe SSD, Windows 11 + WSL2 Ubuntu 24.04).

We moved from `llama.cpp` (`b12995`) on an HDD to [Strata](https://github.com/Niko1221/Strata) (`0.2.29`, `strata-q4-lite 0.1.77` CUDA 13) and [Basalt](https://github.com/jesdga95/basalt) (`v0.7.3`, Blackwell `sm_120`, NVFP4 + DFlash 2) on NVMe, running coding agents through `pi` (`@earendil-works/pi-coding-agent`) and OpenCode.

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

Full reports (Russian):
- [`tests/01-go-single-turn/REPORT.md`](tests/01-go-single-turn/REPORT.md)
- [`tests/02-agent-wavelab-128k/REPORT.md`](tests/02-agent-wavelab-128k/REPORT.md) (generated app source in [`tests/02-agent-wavelab-128k/app/`](tests/02-agent-wavelab-128k/app/))
- [`tests/03-devops-private-repo/REPORT.md`](tests/03-devops-private-repo/REPORT.md) (everyday DevOps packaging into a private GitHub repo + architecture review, 16 turns, 82.0 tok/s median, plus notes on Russian multilingual token leaks without `min_p`)
- [`tests/04-kuzbass-smog-ml-go/REPORT.md`](tests/04-kuzbass-smog-ml-go/REPORT.md) (100% offline Python LightGBM + stdlib Go 418-tree inference server + embedded web dashboard on 137,280 real hourly Kuzbass air quality and weather observations; 107 turns, 117.4K peak context, 92.5 tok/s median, `< 1e-4` Python-vs-Go parity on 25 test vectors, 5/5 blind browser bugfix pass; source and artifacts in [`tests/04-kuzbass-smog-ml-go/app/`](tests/04-kuzbass-smog-ml-go/app/))
- [`tests/05-frontend-antislop-showcase/REPORT.md`](tests/05-frontend-antislop-showcase/REPORT.md) (frontend self-presentation under `antislop` skills + autonomous GitHub Pages deployment; 87 turns, 122.9K peak context, 89.5 tok/s median, 100% pass across 1440/820/390px in light and dark themes; live at [rego2552.github.io/qwen4-showcase](https://rego2552.github.io/qwen4-showcase/) and [ReGo2552/qwen4-showcase](https://github.com/ReGo2552/qwen4-showcase))
- [`tests/06-p2p-e2ee-messenger-go/REPORT.md`](tests/06-p2p-e2ee-messenger-go/REPORT.md) (cloud architect Gemini 4 Neon + local Qwen4-35B-A3B in OpenCode/WSL2 on 128K: serverless P2P E2EE Go messenger with Argon2id vault, `Noise_XX`, Signal Double Ratchet with `PN`, atomic SQLite, offline outbox, CLI + embedded zero-`innerHTML` Web UI; 51 files, 14,236 LOC, 108 tests, 6/6 post-review security/crypto fixes verified; 7.38 h pure GPU time, 8.0 h active agent, 10.0 h wall-clock, 1,194 Strata requests, 1.883M generated tokens, 83.4 tok/s median, 38 compactions, documenting where 128K hits brownfield compaction loops and `5.1x` reasoning overhead at 13-14K LOC; source repo: [ReGo2552/messenger_qwen4_35b_a3b](https://github.com/ReGo2552/messenger_qwen4_35b_a3b))
- [`tests/07-p2p-groups-256k-pi-lsp/REPORT.md`](tests/07-p2p-groups-256k-pi-lsp/REPORT.md) (brownfield follow-up to Test 06 on the same 14.2K-LOC codebase after moving to `pi 1.9.0`, `pi-lsp-extension` (`gopls`), Strata `256K q4_0` (`A5`), and `thinking: medium`: serverless P2P E2EE group chats with Ed25519-signed envelopes, epoch key rotation, 3-node offline gossip sync, API/CLI/Web UI, E2E test, and 6/6 post-review security/protocol fixes; `+5,817` net LOC bringing the repo to 63 files, 20,218 LOC, and 129 `-race` tests; 1 session and 1 compaction up to 243,917 peak tokens; 55.1 min pure GPU time, 4.0x faster for 4.5x more code vs OpenCode 128K brownfield; 86.5 tok/s median decode with a 6.3% drop at 192K-244K (`83.9 tok/s`), 98.77% cache reuse; source repo: [ReGo2552/messenger_qwen4_35b_a3b](https://github.com/ReGo2552/messenger_qwen4_35b_a3b))
- [`tests/08-basalt-vs-strata-8gb/REPORT.md`](tests/08-basalt-vs-strata-8gb/REPORT.md) (direct comparison of Basalt `v0.7.3` NVFP4 + DFlash 2 vs Strata `A3`/`A5` `UD-IQ4_XS` on RTX 5060 8 GB + 48 GB RAM: Windows x64 prebuilt install without VS 2022 or CUDA Toolkit using `.venv` `nvidia-cuda-runtime` and `nvidia-cublas`, 26 s cold load, 1,292 VRAM expert slots at 256K, 4,326-5,782 tok/s cold prefill on 55.2K tokens, 97.1-97.8 tok/s Go code decode, 66-74 tok/s Russian prose decode, and `pi` integration)
- [`tests/09-basalt-rust-tanks-256k/REPORT.md`](tests/09-basalt-rust-tanks-256k/REPORT.md) (first full multi-turn agentic coding test on Basalt `v0.7.3` `B5` 256K NVFP4 + DFlash 2 in `pi` with `rust-analyzer`: zero-intervention one-shot Battle City style terminal tank game in Rust using `ratatui` + `crossterm`, 22 files / 4,492 LOC, 42/42 `cargo test`, `clippy -D warnings`, `fmt --check`, 0 `unsafe`, 0 runtime `.unwrap()`, 735.6 KiB release binary; 86 turns, 0 compactions, 177.1K peak context, 28.99 min GPU time with 4.9% prefill at 3,631 tok/s on 156K, 78.3 tok/s median decode, plus honest audit of 4 unpatched first-pass visual/gameplay defects; source in [`tests/09-basalt-rust-tanks-256k/app/`](tests/09-basalt-rust-tanks-256k/app/))
- [`tests/10-everyday-university-labs-basalt/REPORT.md`](tests/10-everyday-university-labs-basalt/REPORT.md) (everyday university coursework test on Basalt `v0.7.3` `B5` in `pi`: 5 OS/UNIX labs from live instructor HTML pages and PDF slides via `curl` + `pdftotext` covering POSIX monitors, `pselect` + `SIGHUP` TCP server, POSIX `build.sh`, 50-container Docker + `flock` concurrency, and zero-dependency C++17 SHA-1 hardlink deduplication; 187 turns across 5 fresh sessions, 23.53 min GPU time, 81.3 tok/s median decode, 0 compactions, 4/5 ready to submit, plus notes on skipped PDF links and a 43-turn `pselect` debugging spiral through `objdump libc.so.6` and Linux kernel sources)
- [`tests/11-f1-data-analysis-basalt/REPORT.md`](tests/11-f1-data-analysis-basalt/REPORT.md) (blind zero-vision data analysis and visualization test on full Formula 1 history, F1DB `v2026.23.0` 1950-2026 71 MB SQLite / 31 tables, using Basalt `v0.7.3` `B5` in `pi`: single prompt, 121 turns, 0 compactions, 144.3K peak context, 18.81 min GPU time, 80.7 tok/s median decode; reproducible 5-module Python pipeline with 1,407 LOC running in 20.9 s from scratch, 27 metric tables, 11 PNG charts, 4.8 MB standalone Plotly HTML dashboard, and 11 automated sanity checks, paired with an independent SQL and visual audit exposing 7 statistical/domain pitfalls and 8/11 chart layout bugs; generated source in [`tests/11-f1-data-analysis-basalt/app/`](tests/11-f1-data-analysis-basalt/app/))
