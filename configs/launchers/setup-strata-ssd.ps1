# Automated setup script (Windows PowerShell 5.1+):
# 1. Copies Qwen4-35B-A3B (UD-IQ4_XS) GGUF shards from HDD to NVMe SSD (keeping source as backup).
# 2. Installs Strata Terminal into $StrataDataDir on the SSD.
# 3. Downloads CUDA 13 engine + MTP drafter, prepares pack, saves preset, and runs smoke test.

param(
    [string]$SourceModelDir = "E:\models\Qwen4-35B-A3B-UD-IQ4_XS",
    [string]$TargetModelDir = "G:\models\Qwen4-35B-A3B-UD-IQ4_XS",
    [string]$StrataDataDir  = "G:\Strata",
    [string]$PresetName     = "qwen4-agent",
    [string]$ContextSize    = "128k",
    [string]$KV             = "int8",
    [int]$RamKeepGiB        = 4,
    [int]$Port              = 8080,
    [int]$MinFreeGB         = 65
)

$ErrorActionPreference = "Stop"

Write-Host "=== [1/6] Pre-flight checks ===" -ForegroundColor Cyan
if (-not (Test-Path $SourceModelDir)) { throw "Source model directory not found: $SourceModelDir" }
$sourceFiles = Get-ChildItem -Path $SourceModelDir -Filter "*.gguf" -File | Sort-Object Name
if ($sourceFiles.Count -lt 2) { throw "Expected at least 2 GGUF shards in $SourceModelDir." }

$targetDriveLetter = $TargetModelDir.Substring(0, 1)
$tDrive = Get-PSDrive -Name $targetDriveLetter -ErrorAction SilentlyContinue
if (-not $tDrive) { throw "Drive ${targetDriveLetter}:\ not found." }
$freeGB = [math]::Round($tDrive.Free / 1GB, 2)
Write-Host ("Drive {0}:\ free space: {1} GB" -f $targetDriveLetter, $freeGB)
if ($freeGB -lt $MinFreeGB) { throw "Need at least $MinFreeGB GB free on ${targetDriveLetter}:\ (currently $freeGB GB)." }

$portBusy = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($portBusy) { throw "Port $Port is already in use (PID $($portBusy[0].OwningProcess)). Stop existing server first." }

if (-not (Get-Command "nvidia-smi" -ErrorAction SilentlyContinue)) { throw "nvidia-smi not found in PATH." }
& nvidia-smi --query-gpu=name,memory.total,memory.free --format=csv,noheader

Write-Host "`n=== [2/6] Creating directories ===" -ForegroundColor Cyan
foreach ($d in @($TargetModelDir, $StrataDataDir, (Join-Path $StrataDataDir "models"), (Join-Path $StrataDataDir "logs"))) {
    if (-not (Test-Path $d)) { New-Item -ItemType Directory -Path $d -Force | Out-Null; Write-Host "Created: $d" }
}

Write-Host "`n=== [3/6] Copying model to NVMe SSD (backup kept at source) ===" -ForegroundColor Cyan
& robocopy $SourceModelDir $TargetModelDir *.gguf /J /R:2 /W:5
if ($LASTEXITCODE -ge 8) { throw "robocopy failed with exit code $LASTEXITCODE." }

foreach ($sf in $sourceFiles) {
    $tf = Get-Item (Join-Path $TargetModelDir $sf.Name)
    if ($tf.Length -ne $sf.Length) { throw "Size mismatch for $($sf.Name)" }
    Write-Host ("Verified OK: {0} ({1:N2} GB)" -f $tf.Name, ($tf.Length / 1GB)) -ForegroundColor Green
}

Write-Host "`n=== [4/6] Installing Strata Terminal into $StrataDataDir ===" -ForegroundColor Cyan
try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch { }
$env:STRATA_DATA_DIR = $StrataDataDir
[Environment]::SetEnvironmentVariable("STRATA_DATA_DIR", $StrataDataDir, "User")

$strataCmd = Join-Path (Join-Path (Join-Path $StrataDataDir "terminal") "current") (Join-Path "bin" "strata.cmd")
if (-not (Test-Path $strataCmd)) {
    irm -TimeoutSec 120 "https://github.com/Niko1221/Strata/releases/latest/download/install.ps1" | iex
}
& $strataCmd --version
if ($LASTEXITCODE -ne 0) { throw "strata --version failed." }

Write-Host "`n=== [5/6] Preparing Qwen4-35B-A3B + CUDA 13 engine + MTP drafter ===" -ForegroundColor Cyan
& $strataCmd launch `
    --family qwen4-35b-a3b `
    --model ud-iq4_xs `
    --model-path $TargetModelDir `
    --data-dir $StrataDataDir `
    --context $ContextSize `
    --kv $KV `
    --vision off `
    --mtp on `
    --effort high `
    --tune skip `
    --access local `
    --port $Port `
    --save-preset $PresetName `
    --yes `
    --no-tui `
    --set "STRATA_RAM_KEEP_GIB=$RamKeepGiB" `
    --set "kv-resident=32768"
if ($LASTEXITCODE -ne 0) { throw "strata launch failed with exit code $LASTEXITCODE." }

Write-Host "`n=== [6/6] Verifying server ===" -ForegroundColor Cyan
& $strataCmd launch --status
$modelsResp = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/v1/models" -TimeoutSec 15
$activeModelId = $modelsResp.data[0].id
Write-Host "Loaded model ID: $activeModelId" -ForegroundColor Green
Write-Host "Done! Stop server with: strata launch --stop"
