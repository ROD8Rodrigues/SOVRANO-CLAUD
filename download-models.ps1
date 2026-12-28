# Copyright © 2026 Christopher Chanquet — SOVRANO.

param(
    [string]$CoreModel = "qwen3:1.7b",
    [string]$CodeModel = "",
    [switch]$Approve
)

$ErrorActionPreference = "Stop"
$Ollama = Get-Command ollama -ErrorAction SilentlyContinue

if (-not $Approve) {
    Write-Host "Download de modelos nao executado: autorizacao explicita obrigatoria."
    Write-Host "Comandos que seriam executados:"
    Write-Host "  ollama pull $CoreModel"
    if ($CodeModel) {
        Write-Host "  ollama pull $CodeModel"
    } else {
        Write-Host "  (nenhum modelo de codigo configurado; o padrao qwen3-coder:30b exige ~18.5 GB e nao e compativel com 8 GB de RAM)"
    }
    Write-Host ""
    Write-Host "Revise o tamanho e o hardware e execute novamente com -Approve."
    exit 1
}

if (-not $Ollama) {
    Write-Host "Ollama nao encontrado no PATH. Instale o runtime explicitamente e tente novamente."
    Write-Host "Nenhum download ou instalacao automatica foi realizado."
    exit 1
}

Write-Host "Baixando modelo SOVRANO Core: $CoreModel"
& $Ollama.Source pull $CoreModel
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

if ($CodeModel) {
    if ($CodeModel -eq "qwen3-coder:30b") {
        Write-Host "ATENCAO: $CodeModel requer aproximadamente 18.5 GB de memoria e excede o orcamento de 8 GB de RAM."
        Write-Host "O SOVRANO Claud pode usar este fallback/download apenas se voce confirmar que possui hardware suficiente."
    }
    Write-Host "Baixando modelo SOVRANO Code: $CodeModel"
    & $Ollama.Source pull $CodeModel
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
    Write-Host "Configure models.code.provider_model='$CodeModel' e estimated_memory_gb em config/sovrano.json."
}

Write-Host "Download concluido. Verifique com: ollama list"
