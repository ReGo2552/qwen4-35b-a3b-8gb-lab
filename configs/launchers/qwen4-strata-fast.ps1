# Qwen4-35B-A3B (UD-IQ4_XS) on Strata: FAST profile (32K, kv=q4_0, kv-grow, MTP)
# Measured on RTX 5060 8 GB + 48 GB RAM + NVMe SSD:
#   ~104 tok/s short decode (1197 VRAM expert slots, ~71% hit), ~92 tok/s at 11.4K, ~1536 tok/s prefill.

param(
    [string]$ModelDir = "G:\models\Qwen4-35B-A3B-UD-IQ4_XS",
    [string]$StrataDataDir = "G:\Strata",
    [ValidateSet("16k", "32k")]
    [string]$Context = "32k",
    [ValidateSet("int8", "q4_0")]
    [string]$KV = "q4_0",
    [ValidateSet("off", "low", "high", "xhigh")]
    [string]$Effort = "high",
    [int]$RamKeepGiB = 4,
    [int]$Port = 8080,
    [switch]$Tui
)

$ErrorActionPreference = "Stop"
$env:STRATA_DATA_DIR = $StrataDataDir
$StrataCmd = Join-Path (Join-Path (Join-Path $StrataDataDir "terminal") "current") (Join-Path "bin" "strata.cmd")
if (-not (Test-Path $StrataCmd)) { $StrataCmd = "strata" }

$argsList = @(
    "launch",
    "--family", "qwen4-35b-a3b",
    "--model", "ud-iq4_xs",
    "--model-path", $ModelDir,
    "--data-dir", $StrataDataDir,
    "--context", $Context,
    "--kv", $KV,
    "--vision", "off",
    "--mtp", "on",
    "--effort", $Effort,
    "--tune", "skip",
    "--access", "local",
    "--port", "$Port",
    "--save-preset", "qwen4-fast",
    "--restart",
    "--yes",
    "--set", "STRATA_RAM_KEEP_GIB=$RamKeepGiB",
    "--set", "kv-grow=on"
)
if (-not $Tui) {
    $argsList += "--no-tui"
}

& $StrataCmd @argsList
