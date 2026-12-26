# Windows PowerShell 5.1 and pwsh 7. Dot-source to enable the daily commands.
$script:QwenDayRoot = 'G:\Basalt\basalt-55b688b-windows-x64'
$script:QwenDayProfiles = Join-Path $PSScriptRoot '..\daily'
$script:QwenDayPi = Join-Path $PSScriptRoot '..\pi\qwen-day.ts'
$script:QwenDayUrl = 'http://127.0.0.1:8091'
$script:QwenDayState = Join-Path $script:QwenDayRoot 'daily-state.json'

function Get-QwenDayState {
    if (!(Test-Path -LiteralPath $script:QwenDayState)) { return }
    $state = Get-Content -LiteralPath $script:QwenDayState -Raw | ConvertFrom-Json
    $proc = Get-Process -Id $state.processId -ErrorAction SilentlyContinue
    if ($proc -and $proc.Path -eq (Join-Path $script:QwenDayRoot 'bin\basalt.exe') -and
        $proc.StartTime.ToUniversalTime().Ticks.ToString() -eq $state.started) {
        return $state
    }
}

function qwen-day-status {
    $state = Get-QwenDayState
    if (!$state) { Write-Host 'Qwen Day is stopped.'; return }
    $health = Invoke-RestMethod "$script:QwenDayUrl/health" -TimeoutSec 5 -ErrorAction Stop
    $catalog = Invoke-RestMethod "$script:QwenDayUrl/v1/models" -TimeoutSec 5 -ErrorAction Stop
    [pscustomobject]@{
        Profile = $state.profile
        Loaded = $health.loaded
        Context = $health.max_context
        Images = $health.images
        Models = $catalog.data.id -join ', '
        URL = "$script:QwenDayUrl/v1"
    }
}

function qwen-day-stop {
    $state = Get-QwenDayState
    if (!$state) { return }
    & taskkill.exe /PID $state.processId /T /F | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Failed to stop the daily server.' }
    Remove-Item -LiteralPath $script:QwenDayState
}

function qwen-day-start {
    param([ValidateSet('daily','multi','text','light','lora')][string]$Profile = 'daily')
    $state = Get-QwenDayState
    if ($state -and $state.profile -ne $Profile) {
        throw "Profile $($state.profile) is already active. Close sessions, then run qwen-day-stop before changing profiles."
    }
    if (!$state) {
        if (Get-Process -Name basalt -ErrorAction SilentlyContinue) {
            throw 'Another Basalt process is active. Stop that server first to free VRAM.'
        }
        if (Get-NetTCPConnection -LocalPort 8091 -State Listen -ErrorAction SilentlyContinue) {
            throw 'Port 8091 is already occupied.'
        }
        $cfg = Join-Path $script:QwenDayRoot "daily-$Profile.json"
        Copy-Item -LiteralPath (Join-Path $script:QwenDayProfiles "$Profile.json") -Destination $cfg -ErrorAction Stop
        $proc = Start-Process -FilePath (Join-Path $script:QwenDayRoot 'bin\basalt.exe') -ArgumentList "serve --config `"$cfg`"" `
            -WorkingDirectory $script:QwenDayRoot -WindowStyle Hidden -PassThru -ErrorAction Stop `
            -RedirectStandardOutput "$script:QwenDayRoot\day.log" `
            -RedirectStandardError "$script:QwenDayRoot\day-error.log"
        $state = @{
            processId = $proc.Id
            started = $proc.StartTime.ToUniversalTime().Ticks.ToString()
            profile = $Profile
            config = $cfg
        }
        $state | ConvertTo-Json | Set-Content -Encoding ascii -LiteralPath $script:QwenDayState
    }
    $deadline = (Get-Date).AddSeconds(180)
    do {
        if (!(Get-Process -Id $state.processId -ErrorAction SilentlyContinue)) {
            Get-Content "$script:QwenDayRoot\day*.log" -Tail 6
            throw 'Daily server exited. See day.log and day-error.log.'
        }
        try {
            $health = Invoke-RestMethod "$script:QwenDayUrl/health" -TimeoutSec 3 -ErrorAction Stop
            if ($health.loaded -and $health.model -eq 'qwen4-local') { return }
        } catch { }
        Start-Sleep -Seconds 1
    } while ((Get-Date) -lt $deadline)
    throw 'Server still loading after 180 seconds. Check qwen-day-status and day.log.'
}

function Invoke-QwenDayPi {
    param([string]$Model, [string[]]$PiArgs)
    $state = Get-QwenDayState
    if ($Model -eq 'qwen4-open') {
        if ($state -and $state.profile -ne 'lora') {
            throw "Active profile '$($state.profile)' is base-only (no LoRA loaded). Run 'qwen-day-stop; qwen-day-lora' (or 'qwen-day-start lora') when you need OpenUncensored."
        }
        qwen-day-start -Profile 'lora'
    } else {
        if ($state) { qwen-day-start -Profile $state.profile } else { qwen-day-start -Profile 'daily' }
    }
    $state = Get-QwenDayState
    $oldConfig = $env:QWEN_DAY_CONFIG
    $oldAdapter = $env:BASALT_LORA
    try {
        $env:QWEN_DAY_CONFIG = $state.config
        $env:BASALT_LORA = $null
        pi -e $script:QwenDayPi --model "qwen-day/$Model" @PiArgs
    } finally {
        $env:QWEN_DAY_CONFIG = $oldConfig
        $env:BASALT_LORA = $oldAdapter
    }
}

function qwen-day { Invoke-QwenDayPi -Model 'qwen4-local' -PiArgs $args }
function qwen-day-lora { Invoke-QwenDayPi -Model 'qwen4-open' -PiArgs $args }
