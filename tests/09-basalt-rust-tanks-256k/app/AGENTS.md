# Workspace Rules (rust_tanks_qwen4)

- Language: Rust (stable 2021/2024 edition). Target: Linux/WSL2 terminal (`ratatui` + `crossterm`).
- LSP: `rust-analyzer` is enabled via `pi-lsp-extension`. Prefer `code_overview`, `lsp_symbols`, and `lsp_diagnostics` over re-reading whole files.
- Architecture: keep `src/game/` strictly decoupled from `ratatui`/`crossterm` so all physics, AI, map parsing, and wave logic are deterministically testable with `cargo test`.
- Hygiene: zero `unsafe`, no `.unwrap()`/`.expect()` in the runtime game loop or UI render loop, no `TODO`/`FIXME` stubs, keep modules focused (~150-350 lines each).
- Quality gate before finishing: `cargo fmt --check`, `cargo clippy --all-targets -- -D warnings`, `cargo test`, `cargo build --release`.
