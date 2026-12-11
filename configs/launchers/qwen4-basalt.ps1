# Qwen4-35B-A3B (NVFP4) on Basalt v0.7.3 (RTX 5060 8 GB + 48 GB RAM).
# Default B5 profile (256K, kv=nvfp4, kv-resident=20480, DFlash 2, PLE in RAM):
#   1292 VRAM expert slots (2.13 GiB), 26 s cold load, 6.6 GiB free RAM,
#   ~97 tok/s Go code decode, ~74 tok/s RU prose, ~4326 tok/s cold prefill (55K), ~81 tok/s long decode.
#
# Optional flags:
#   -Context 128k                 higher prefill (~5782 tok/s on 55K) and ~8.7 GiB free RAM
#   -PleIO direct                 keep 10.7 GiB PLE table on NVMe (~18.5 GiB free RAM, ~7-10 tok/s slower decode)
#   -Drafter mtp                  switch from DFlash 2 to native MTP drafter
#   -ScriptFilter auto|ban-cjk    suppress CJK/foreign script leakage on non-English output
#   -Vision dynamic               enable built-in vision tower

param(
    [string]$BasaltDir = "G:\Basalt\basalt-v0.7.3-windows-x64",
    [string]$ModelPath = "G:\models\Qwen4-35B-A3B-Basalt\Qwen4-35B-A3B-NVFP4.basalt",
    [string]$Alias = "qwen4-35b-a3b-nvfp4",
    [ValidateSet("32k", "64k", "128k", "256k")]
    [string]$Context = "256k",
    [ValidateSet("nvfp4", "int8", "q4_0", "fp16")]
    [string]$KV = "nvfp4",
    [int]$KVResident = 20480,
    [ValidateSet("dflash2", "mtp", "off")]
    [string]$Drafter = "dflash2",
    [ValidateSet("ram", "direct")]
    [string]$PleIO = "ram",
    [ValidateSet("none", "low", "medium", "high", "xhigh")]
    [string]$Effort = "medium",
    [ValidateSet("off", "auto", "ban-cjk")]
    [string]$ScriptFilter = "off",
    [ValidateSet("off", "dynamic")]
    [string]$Vision = "off",
    [int]$RamReserveMiB = 3072,
    [int]$Port = 8080,
    [string]$HostAddr = "127.0.0.1"
)

$ErrorActionPreference = "Stop"

$basaltExe = Join-Path $BasaltDir "bin\basalt.exe"
$cudaBin   = Join-Path $BasaltDir ".venv\Lib\site-packages\nvidia\cu13\bin\x86_64"

if (-not (Test-Path $basaltExe)) {
    throw "basalt.exe not found at $basaltExe"
}
if (-not (Test-Path $ModelPath)) {
    throw "Model pack not found at $ModelPath"
}
if (Test-Path $cudaBin) {
    # Prepend venv CUDA 13 runtime DLLs so basalt.exe does not require a full CUDA Toolkit install.
    $env:PATH = "$cudaBin;" + $env:PATH
} else {
    Write-Warning "CUDA 13 venv bin directory not found at $cudaBin; relying on system PATH."
}

$ctxMap = @{
    "32k"  = 32768
    "64k"  = 65536
    "128k" = 131072
    "256k" = 262144
}
$maxCtx = $ctxMap[$Context]

$argsList = @(
    "serve",
    $ModelPath,
    "--alias", $Alias,
    "--host", $HostAddr,
    "--port", "$Port",
    "--max-context", "$maxCtx",
    "--kv", $KV,
    "--ple-io", $PleIO,
    "--ram-reserve-mib", "$RamReserveMiB",
    "--reasoning-effort", $Effort
)

if ($KVResident -gt 0 -and $maxCtx -gt $KVResident) {
    $argsList += @("--kv-resident", "$KVResident")
}

if ($Drafter -eq "off") {
    $argsList += @("--spec", "0")
} else {
    $argsList += @("--drafter", $Drafter)
}

if ($ScriptFilter -ne "off") {
    $argsList += @("--script-filter", $ScriptFilter)
}

if ($Vision -ne "off") {
    $argsList += @("--vision", $Vision)
}

Write-Host "Starting Basalt: $basaltExe $($argsList -join ' ')"
& $basaltExe @argsList
