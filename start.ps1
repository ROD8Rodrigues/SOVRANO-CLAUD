# Copyright © 2026 Christopher Chanquet — SOVRANO.

param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$CliArgs
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $Root ".venv\Scripts\python.exe"

if (-not (Test-Path $Python)) {
    Write-Host "Ambiente virtual ausente; executando install.ps1..."
    & (Join-Path $Root "install.ps1")
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
}

$SourcePath = Join-Path $Root "src"
$env:PYTHONPATH = if ($env:PYTHONPATH) { "$SourcePath;$env:PYTHONPATH" } else { $SourcePath }
$env:PYTHONIOENCODING = "utf-8"

Push-Location $Root
try {
    if ($CliArgs.Count -gt 0) {
        & $Python -m sovrano.cli serve @CliArgs
    } else {
        & $Python -m sovrano.cli serve
    }
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
