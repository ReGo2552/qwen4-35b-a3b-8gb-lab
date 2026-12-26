# Run in a separate PowerShell. Ctrl+C stops the foreground server.
param(
    [string]$BasaltDir = "G:\Basalt\basalt-qwen4-lora-windows-x64",
    [string]$ModelDir = "G:\models\Qwen4-35B-A3B-Basalt",
    [int]$Port = 18081,
    [switch]$Mtp,
    [switch]$TextOnly
)
$ErrorActionPreference = 'Stop'
$pack = Join-Path $ModelDir 'Qwen4-35B-A3B-NVFP4.basalt'
$params = @('serve', $pack, '--alias', 'qwen', '--host', '127.0.0.1', '--port', "$Port",
    '--max-running', '1', '--kv', 'nvfp4', '--kv-resident', '20480', '--pool-workers', '4',
    '--lora-vram-mib', '4', '--lora-root', (Join-Path $ModelDir 'adapters'), '--ram-reserve-mib', '3072')
if ($Mtp) {
    $params += @('--max-context','131072','--ple-io','direct','--drafter','mtp','--spec','4','--prompt-cache','1')
} else {
    $params += @('--max-context','262144','--ple-io','ram','--drafter','dflash2','--spec','8','--prompt-cache','6')
}
if (-not $TextOnly) { $params += @('--vision','dynamic') }
Push-Location $BasaltDir
try {
    & (Join-Path $BasaltDir 'bin\basalt.exe') @params
} finally {
    Pop-Location
}
