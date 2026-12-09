param(
    [ValidateSet("baseline", "tuned", "tuned_t06")]
    [string]$Profile = "tuned",
    [string]$Cases = "cases_realistic",
    [string]$Url = "http://127.0.0.1:8080/v1/chat/completions",
    [string]$Model = "qwen4-35b-a3b",
    [string]$Filter = "",
    [double]$Temp = -1,
    [double]$MinP = -1,
    [int]$MaxTokens = 6144,
    [string]$OutDir = ""
)

$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    Write-Host "Building eval-runner.exe..."
    go build -o eval-runner.exe ./runner

    $argsList = @(
        "-url", $Url,
        "-model", $Model,
        "-cases", $Cases,
        "-max-tokens", $MaxTokens
    )

    if ($Filter -ne "") {
        $argsList += @("-filter", $Filter)
    }

    switch ($Profile) {
        "baseline" {
            if ($OutDir -eq "") { $OutDir = "results\realistic_baseline" }
        }
        "tuned" {
            if ($OutDir -eq "") { $OutDir = "results\realistic_tuned_t10" }
            $argsList += @("-sysprompt", "..\..\configs\prompts\go-system-prompt.md")
        }
        "tuned_t06" {
            if ($OutDir -eq "") { $OutDir = "results\realistic_tuned_t06" }
            $argsList += @("-sysprompt", "..\..\configs\prompts\go-system-prompt.md")
            if ($Temp -lt 0) { $Temp = 0.6 }
            if ($MinP -lt 0) { $MinP = 0.01 }
        }
    }

    if ($Temp -ge 0) {
        $argsList += @("-temp", $Temp.ToString([System.Globalization.CultureInfo]::InvariantCulture))
    }
    if ($MinP -ge 0) {
        $argsList += @("-min-p", $MinP.ToString([System.Globalization.CultureInfo]::InvariantCulture))
    }

    $argsList += @("-out", $OutDir)

    Write-Host "Running eval-runner.exe $($argsList -join ' ')"
    & .\eval-runner.exe @argsList
} finally {
    Pop-Location
}
