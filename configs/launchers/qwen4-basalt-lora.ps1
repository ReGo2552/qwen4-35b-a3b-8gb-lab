# Native Windows launcher for basalt-qwen4-lora (RTX 5060 8 GB + 48 GB RAM).
# Defaults to the fastest verified 256K uncensored profile:
#   256K, kv=nvfp4, kv-resident=20480, ple-io=ram, ram-reserve-mib=3072,
#   dflash2 --spec 8, --lora-vram-mib 4, --prompt-cache 6, auto-loads OpenUncensored.
#   (0 experts on SSD, 10.7 GiB PLE in RAM, 1338 VRAM slots, 92-113 tok/s on 32.5K, TTFT 0.35-0.36 s)
#
# Examples:
#   .\configs\launchers\qwen4-basalt-lora.ps1
#   .\configs\launchers\qwen4-basalt-lora.ps1 -Adapter nchapman -Drafter mtp
#   .\configs\launchers\qwen4-basalt-lora.ps1 -Context 128k -Drafter mtp -Adapter OpenUncensored
#   .\configs\launchers\qwen4-basalt-lora.ps1 -Adapter trial-14

param(
    [string]$BasaltDir = "G:\Basalt\basalt-qwen4-lora-windows-x64",
    [string]$ModelPath = "G:\models\Qwen4-35B-A3B-Basalt\Qwen4-35B-A3B-NVFP4.basalt",
    [string]$LoraRoot = "G:\models\Qwen4-35B-A3B-Basalt\adapters",
    [string]$Alias = "qwen4-35b-a3b-nvfp4",
    [ValidateSet("128k", "256k")]
    [string]$Context = "256k",
    [ValidateSet("dflash2", "mtp")]
    [string]$Drafter = "dflash2",
    [string]$Adapter = "OpenUncensored",
    [int]$LoraVramMiB = 0,
    [ValidateSet("ram", "direct")]
    [string]$PleIO = "ram",
    [int]$RamReserveMiB = 3072,
    [int]$KVResident = 20480,
    [int]$PoolWorkers = 4,
    [int]$PromptCache = 6,
    [int]$Port = 8080,
    [string]$HostAddr = "127.0.0.1"
)

$ErrorActionPreference = "Stop"

$basaltExe = Join-Path $BasaltDir "bin\basalt.exe"
if (-not (Test-Path $basaltExe)) {
    throw "basalt.exe not found at $basaltExe"
}
if (-not (Test-Path $ModelPath)) {
    throw "Model pack not found at $ModelPath"
}
if (-not (Test-Path $LoraRoot)) {
    throw "LoRA root directory not found at $LoraRoot"
}
if ($Adapter -ne "none" -and -not (Test-Path (Join-Path $LoraRoot $Adapter))) {
    throw "Adapter folder not found: $(Join-Path $LoraRoot $Adapter)"
}

# Add fallback CUDA 13 DLL path if cublas64_13.dll is not placed beside basalt.exe.
$binDir = Join-Path $BasaltDir "bin"
if (-not (Test-Path (Join-Path $binDir "cublas64_13.dll"))) {
    $fallbackCuda = "G:\Basalt\basalt-v0.7.3-windows-x64\.venv\Lib\site-packages\nvidia\cu13\bin\x86_64"
    if (Test-Path $fallbackCuda) {
        $env:PATH = "$fallbackCuda;" + $env:PATH
    }
}

$maxCtx = if ($Context -eq "128k") { 131072 } else { 262144 }
$spec = if ($Drafter -eq "mtp") { 4 } else { 8 }

# Auto-pick compact VRAM reserve: 4 MiB fits OpenUncensored (1.7 MiB) and nchapman (2.1 MiB) and frees ~197 expert slots.
if ($LoraVramMiB -le 0) {
    $LoraVramMiB = if ($Adapter -eq "trial-14") { 68 } else { 4 }
}

$argsList = @(
    "serve",
    $ModelPath,
    "--alias", $Alias,
    "--host", $HostAddr,
    "--port", "$Port",
    "--max-running", "1",
    "--max-context", "$maxCtx",
    "--kv", "nvfp4",
    "--kv-resident", "$KVResident",
    "--ple-io", $PleIO,
    "--ram-reserve-mib", "$RamReserveMiB",
    "--pool-workers", "$PoolWorkers",
    "--drafter", $Drafter,
    "--spec", "$spec",
    "--prompt-cache", "$PromptCache",
    "--lora-root", $LoraRoot,
    "--lora-vram-mib", "$LoraVramMiB"
)

$loaderProc = $null
if ($Adapter -ne "none") {
    $venvPy = Join-Path $BasaltDir ".venv\Scripts\python.exe"
    $pyExe = if (Test-Path $venvPy) { $venvPy } else { "python" }
    $url = "http://${HostAddr}:${Port}/v1/load_lora_adapter"
    $pyCode = @"
import json, os, time, urllib.request
for k in ['http_proxy','https_proxy','HTTP_PROXY','HTTPS_PROXY','all_proxy','ALL_PROXY']:
    os.environ.pop(k, None)
data = json.dumps({'lora_name': '$Adapter'}).encode()
for _ in range(180):
    try:
        req = urllib.request.Request('$url', data=data, headers={'Content-Type':'application/json'}, method='POST')
        with urllib.request.urlopen(req, timeout=10) as r:
            body = r.read().decode()
            print('\n[launcher] LoRA ready: ' + body, flush=True)
            print('[launcher] Send "lora": "$Adapter" in POST http://${HostAddr}:${Port}/v1/chat/completions', flush=True)
            raise SystemExit(0)
    except Exception:
        time.sleep(1)
print('[launcher] Warning: timed out registering adapter $Adapter', flush=True)
"@
    $b64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($pyCode))
    $loaderProc = Start-Process -FilePath $pyExe -ArgumentList "-c", "import base64;exec(base64.b64decode('$b64').decode())" -NoNewWindow -PassThru
}

Write-Host "[launcher] Starting native Windows Basalt LoRA: ctx=$Context drafter=$Drafter spec=$spec ple-io=$PleIO lora-vram-mib=$LoraVramMiB adapter=$Adapter"
try {
    Push-Location $BasaltDir
    & $basaltExe @argsList
} finally {
    Pop-Location
    if ($loaderProc -and -not $loaderProc.HasExited) {
        Stop-Process -Id $loaderProc.Id -Force -ErrorAction SilentlyContinue
    }
}
