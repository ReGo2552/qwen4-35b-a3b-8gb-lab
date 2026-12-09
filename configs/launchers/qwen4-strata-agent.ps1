# Qwen4-35B-A3B (UD-IQ4_XS) on Strata: AGENT profile (128K, kv=int8, kv-resident=32768, MTP)
# Measured on RTX 5060 8 GB + 48 GB RAM + NVMe SSD:
#   ~101.7 tok/s short decode, ~103.2 tok/s decode at 38.6K context, ~1694 tok/s prefill.
#   125-turn WaveLab agentic stress test (up to 124.3K tokens): median 85.5 tok/s, 99.87% cache reuse.
#
# Optional flags:
#   -Context 256k -KV q4_0   for ultra-long 256K sessions (~80-92 tok/s)
#   -NoMtp                   for max prompt prefill (~2685 tok/s on 38.6K, 69 tok/s short decode)
#   -Tui                     open Strata's interactive live monitor

param(
    [string]$ModelDir = "G:\models\Qwen4-35B-A3B-UD-IQ4_XS",
    [string]$StrataDataDir = "G:\Strata",
    [ValidateSet("64k", "128k", "256k")]
    [string]$Context = "128k",
    [ValidateSet("int8", "q4_0")]
    [string]$KV = "int8",
    [ValidateSet("off", "low", "high", "xhigh")]
    [string]$Effort = "high",
    [int]$RamKeepGiB = 4,
    [int]$Port = 8080,
    [switch]$NoMtp,
    [switch]$Tui
)

$ErrorActionPreference = "Stop"
$env:STRATA_DATA_DIR = $StrataDataDir
$StrataCmd = Join-Path (Join-Path (Join-Path $StrataDataDir "terminal") "current") (Join-Path "bin" "strata.cmd")
if (-not (Test-Path $StrataCmd)) { $StrataCmd = "strata" }

$mtpMode = if ($NoMtp) { "off" } else { "on" }
$kvRes   = if ($Context -eq "256k") { "16384" } else { "32768" }

$argsList = @(
    "launch",
    "--family", "qwen4-35b-a3b",
    "--model", "ud-iq4_xs",
    "--model-path", $ModelDir,
    "--data-dir", $StrataDataDir,
    "--context", $Context,
    "--kv", $KV,
    "--vision", "off",
    "--mtp", $mtpMode,
    "--effort", $Effort,
    "--tune", "skip",
    "--access", "local",
    "--port", "$Port",
    "--save-preset", "qwen4-agent",
    "--restart",
    "--yes",
    "--set", "STRATA_RAM_KEEP_GIB=$RamKeepGiB",
    "--set", "kv-resident=$kvRes"
)
if (-not $Tui) {
    $argsList += "--no-tui"
}

& $StrataCmd @argsList
