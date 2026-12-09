# Baseline fallback launcher for llama.cpp (Qwen4-35B-A3B UD-IQ4_XS, 32K, MTP)
# Measured on RTX 5060 8 GB + 48 GB RAM: ~6.4 GB VRAM, ~40-42 tok/s.
# Note: on NVMe SSD you can switch `--load-mode none --lazy-mode off` to `--load-mode mmap --lazy-mode on`.

param(
    [string]$LlamaDir = ".\llama-b12995",
    [string]$ModelPath = "G:\models\Qwen4-35B-A3B-UD-IQ4_XS\Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf",
    [int]$Port = 8080,
    [switch]$UseMmap
)

$ErrorActionPreference = "Stop"
$loadMode = if ($UseMmap) { "mmap" } else { "none" }
$lazyMode = if ($UseMmap) { "on" } else { "off" }

Push-Location $LlamaDir
try {
    .\llama-server.exe `
      -m $ModelPath `
      --alias qwen4-35b-a3b `
      -ngl 99 --n-cpu-moe 34 `
      --spec-type draft-mtp --spec-draft-n-max 2 `
      -ot per_layer_token_embd=CPU --load-mode $loadMode --lazy-mode $lazyMode `
      -fa on -np 1 -t 6 `
      -c 32768 -b 512 -ub 512 `
      -ctk q8_0 -ctv q8_0 `
      --reasoning-budget 4096 `
      --no-reasoning-preserve `
      --jinja `
      --temp 0.6 --top-p 0.95 --top-k 20 --min-p 0.01 `
      --host 127.0.0.1 --port $Port
} finally {
    Pop-Location
}
