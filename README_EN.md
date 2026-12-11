# Qwen4-35B-A3B on 8 GB VRAM (RTX 5060 + 48 GB RAM)

> [Full Russian version: README.md](README.md) | [Live interactive showcase (built & deployed by Qwen4 itself under antislop rules): rego2552.github.io/qwen4-showcase](https://rego2552.github.io/qwen4-showcase/)

Reproducible benchmarks, launcher scripts, troubleshooting notes, and agentic coding tests for **Qwen4-35B-A3B (`Unsloth UD-IQ4_XS`)** on an 8 GB VRAM desktop GPU (NVIDIA RTX 5060 8 GB, Ryzen 5 5600, 48 GB DDR4, 1 TB NVMe SSD, Windows 11).

We migrated from `llama.cpp` (`b12995`) on an HDD to [Strata](https://github.com/Niko1221/Strata) (`0.2.29`, Terminal `0.1.78`, `strata-q4-lite 0.1.77` CUDA 13) on NVMe and tested the model as a coding agent in `pi` (`@earendil-works/pi-coding-agent`).

## What mattered most on 8 GB VRAM + 48 GB RAM

1. Moving from `llama.cpp` to Strata raised decode speed from ~38-42 tok/s (`32K`) to 101.7-106.2 tok/s while expanding usable context 4x to `128K` (and `256K` with `q4_0` KV).
2. Setting `STRATA_RAM_KEEP_GIB=4` made the largest single difference (+25-30% speed). With the default `8 GiB` reserve on 48 GB RAM, Strata left the 10.7 GiB PLE n-gram table on SSD and topped out around 74.5 tok/s. Lowering the reserve to `4 GiB` let Strata lock both the 16.25 GiB expert arena and the 10.7 GiB PLE table in RAM (`--ple-io ram`) while keeping 6-7 GB of system RAM free.
3. On 8-12 GB cards, Unsloth `UD-IQ4_XS` GGUF through Strata's `strata` + `iq_pack` path beat both `.strata` native packs. `Compact` (~2.13 bpw) lost ~4-5% accuracy and reasoned roughly twice as long; `Balanced` (22.6 GB) slowed to 27-38 tok/s when spilling to RAM on <24 GB cards.

## Measured Configurations (RTX 5060 8 GB, 48 GB RAM, Windows 11)

All Strata runs below used `Qwen4-35B-A3B-UD-IQ4_XS`, `temperature=0.0`, `reasoning_effort=none`, and unique prompt tags to disable prefix caching during cold prefill probes.

| Config | Context / KV | MTP | VRAM expert slots (hit) | Short decode | Long prefill | Long decode | Free RAM |
|---|---|---|---:|---:|---:|---:|---:|
| `F1` default (`RAM_KEEP=8`) | `32K` `int8` | ON | 860 (57.8%) | 74.5 tok/s | 1251.9 tok/s (11.4K) | 73.9 tok/s | 14.1 GB |
| `F2` (`RAM_KEEP=4`) | `32K` `int8` | ON | 923 (65.4%) | 93.5 tok/s | 1638.9 tok/s (11.4K) | 93.5 tok/s | 6.6 GB |
| `F4` fast (`kv-grow=on`) | `16K` `q4_0` | ON | 1197 (70.8%) | 104.0 tok/s | 1536.2 tok/s (11.4K) | 92.3 tok/s | 7.2 GB |
| `A2` (`kv-resident=16384`) | `128K` `q4_0` | ON | 1105 (69.9%) | 106.2 tok/s | 1557.6 tok/s (38.6K) | 96.3 tok/s | 6.6 GB |
| `A3` agent (`kv-resident=32768`) | `128K` `int8` | ON | 949 (67.7%) | 101.7 tok/s | 1693.9 tok/s (38.6K) | 103.2 tok/s | 6.0 GB |
| `A4` prefill-heavy | `128K` `int8` | OFF | 1637 (75.9%) | 69.1 tok/s | 2685.3 tok/s (38.6K) | 95.7 tok/s | 6.3 GB |
| `A5` long-context | `256K` `q4_0` | ON | 950 (70.8%) | 80.0 tok/s | 1493.3 tok/s (38.6K) | 92.4 tok/s | 5.9 GB |

Raw JSON results live in [`data/`](data/). Parameterized PowerShell launchers live in [`configs/launchers/`](configs/launchers/).

## 128K Agentic Stress Test (`WaveLab`)

Using profile `A3` (`128K`, `int8`, `kv-resident=32768`, `MTP on`, `STRATA_RAM_KEEP_GIB=4`) inside `pi`, we asked Qwen4-35B-A3B to build **WaveLab** from an empty directory: a 6-module interactive physics and telecom simulator (React 19, TypeScript, Vite, Vitest, 60 FPS HTML5 Canvas, Web Audio API).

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
- [`tests/04-kuzbass-smog-ml-go/REPORT.md`](tests/04-kuzbass-smog-ml-go/REPORT.md) (100% offline Python LightGBM + stdlib Go 418-tree inference server + embedded web dashboard on 137,280 real hourly Kuzbass air quality & weather observations; 107 turns, 117.4K peak context, 92.5 tok/s median, `< 1e-4` Python-vs-Go parity on 25 test vectors, 5/5 blind browser bugfix pass; source and artifacts in [`tests/04-kuzbass-smog-ml-go/app/`](tests/04-kuzbass-smog-ml-go/app/))
- [`tests/05-frontend-antislop-showcase/REPORT.md`](tests/05-frontend-antislop-showcase/REPORT.md) (frontend self-presentation under `antislop` skills + autonomous GitHub Pages deployment; 87 turns, 122.9K peak context, 89.5 tok/s median, 100% pass across 1440/820/390px in light & dark themes; live at [rego2552.github.io/qwen4-showcase](https://rego2552.github.io/qwen4-showcase/) and [ReGo2552/qwen4-showcase](https://github.com/ReGo2552/qwen4-showcase))
- [`tests/06-p2p-e2ee-messenger-go/REPORT.md`](tests/06-p2p-e2ee-messenger-go/REPORT.md) (cloud architect Gemini 4 Neon + local Qwen4-35B-A3B in OpenCode/WSL2 on 128K: serverless P2P E2EE Go messenger with Argon2id vault, `Noise_XX`, Signal Double Ratchet with `PN`, atomic SQLite, offline outbox, CLI + embedded zero-`innerHTML` Web UI; 51 files, 14,236 LOC, 108 tests, 6/6 post-review security/crypto fixes verified; **7.38 h pure GPU time** / 8.0 h active agent / 10.0 h wall-clock, 1,194 Strata requests, 1.883M generated tokens, 83.4 tok/s median, 38 compactions — documenting where 128K hits brownfield compaction loops & `5.1x` reasoning overhead at ~13-14K LOC; source repo: [ReGo2552/messenger_qwen4_35b_a3b](https://github.com/ReGo2552/messenger_qwen4_35b_a3b))
- [`tests/07-p2p-groups-256k-pi-lsp/REPORT.md`](tests/07-p2p-groups-256k-pi-lsp/REPORT.md) (direct brownfield follow-up to Test 06 on the same 14.2K-LOC codebase, switching to **`pi 1.9.0` + `pi-lsp-extension` (`gopls`) + Strata `256K q4_0` (`A5`) + `thinking: medium`**: serverless P2P E2EE group chats with Ed25519-signed envelopes, epoch key rotation, 3-node offline gossip sync, API/CLI/Web UI, E2E test + 6/6 post-review security/protocol fixes; **`+5,817` net LOC** bringing the repo to 63 files / 20,218 LOC / 129 `-race` tests, **1 session & 1 compaction** up to **243,917 peak tokens**, **55.1 min pure GPU time** — `4.0x` faster for `4.5x` more code vs OpenCode 128K brownfield — **86.5 tok/s** median decode with only a `6.3%` drop at `192K–244K` (`83.9 tok/s`), `98.77%` cache reuse; source repo: [ReGo2552/messenger_qwen4_35b_a3b](https://github.com/ReGo2552/messenger_qwen4_35b_a3b))
