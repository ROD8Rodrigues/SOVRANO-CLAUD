# Copyright © 2026 Christopher Chanquet — SOVRANO.

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Venv = Join-Path $Root ".venv"
$VenvPython = Join-Path $Venv "Scripts\python.exe"
$LocalUv = Join-Path $Root ".tools\uv\uv.exe"

function Resolve-Uv {
    if (Test-Path $LocalUv) {
        return $LocalUv
    }
    $command = Get-Command uv -ErrorAction SilentlyContinue
    if ($command) {
        return $command.Source
    }
    return $null
}

$Uv = Resolve-Uv
if (-not (Test-Path $VenvPython)) {
    $PythonVersion = if ($env:SOVRANO_PYTHON) { $env:SOVRANO_PYTHON } else { "3.12" }
    if ($Uv) {
        Write-Host "Criando ambiente virtual com uv (Python $PythonVersion)..."
        & $Uv venv $Venv --python $PythonVersion
    } else {
        $SystemPython = Get-Command python -ErrorAction SilentlyContinue
        if (-not $SystemPython) {
            throw "Nem uv nem python foram encontrados. Instale o uv (https://docs.astral.sh/uv/) ou Python 3.11+ e execute novamente."
        }
        Write-Host "Criando ambiente virtual com $($SystemPython.Source)..."
        & $SystemPython.Source -m venv $Venv
    }
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $VenvPython)) {
        throw "Falha ao criar o ambiente virtual."
    }
}

Push-Location $Root
try {
    if ($Uv) {
        Write-Host "Instalando dependencias com uv..."
        & $Uv pip install --python $VenvPython -e ".[dev]"
    } else {
        Write-Host "Instalando dependencias com pip..."
        & $VenvPython -m pip install --upgrade pip
        & $VenvPython -m pip install -e ".[dev]"
    }
    if ($LASTEXITCODE -ne 0) {
        throw "Falha ao instalar as dependencias."
    }
} finally {
    Pop-Location
}

Write-Host ""
Write-Host "SOVRANO Claud instalado com sucesso."
Write-Host "Proximos passos:"
Write-Host "  1. Copie .env.example para .env e ajuste o necessario (nunca versione o .env)."
Write-Host "  2. Opcional e sob autorizacao explicita: .\download-models.ps1 -Approve"
Write-Host "  3. Inicie o servidor: .\start.ps1"
