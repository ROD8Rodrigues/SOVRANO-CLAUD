#!/usr/bin/env bash
# Copyright © 2026 Christopher Chanquet — SOVRANO.
set -euo pipefail

CORE_MODEL="qwen3:1.7b"
CODE_MODEL=""
APPROVE=0

while [ $# -gt 0 ]; do
  case "$1" in
    --approve)
      APPROVE=1
      shift
      ;;
    --core-model)
      CORE_MODEL="${2:-}"
      shift 2
      ;;
    --code-model)
      CODE_MODEL="${2:-}"
      shift 2
      ;;
    *)
      echo "Uso: $0 [--approve] [--core-model MODELO] [--code-model MODELO]" >&2
      exit 2
      ;;
  esac
done

if [ "$APPROVE" -ne 1 ]; then
  echo "Download de modelos nao executado: autorizacao explicita obrigatoria."
  echo "Comandos que seriam executados:"
  echo "  ollama pull $CORE_MODEL"
  if [ -n "$CODE_MODEL" ]; then
    echo "  ollama pull $CODE_MODEL"
  else
    echo "  (nenhum modelo de codigo configurado; o padrao qwen3-coder:30b exige ~18.5 GB e nao e compativel com 8 GB de RAM)"
  fi
  echo
  echo "Revise o tamanho e o hardware e execute novamente com --approve."
  exit 1
fi

if ! command -v ollama >/dev/null 2>&1; then
  echo "Ollama nao encontrado no PATH. Instale o runtime explicitamente e tente novamente."
  echo "Nenhum download ou instalacao automatica foi realizado."
  exit 1
fi

echo "Baixando modelo SOVRANO Core: $CORE_MODEL"
ollama pull "$CORE_MODEL"

if [ -n "$CODE_MODEL" ]; then
  if [ "$CODE_MODEL" = "qwen3-coder:30b" ]; then
    echo "ATENCAO: $CODE_MODEL requer aproximadamente 18.5 GB de memoria e excede o orcamento de 8 GB de RAM."
    echo "O SOVRANO Claud pode usar este fallback/download apenas se voce confirmar que possui hardware suficiente."
  fi
  echo "Baixando modelo SOVRANO Code: $CODE_MODEL"
  ollama pull "$CODE_MODEL"
  echo "Configure models.code.provider_model='$CODE_MODEL' e estimated_memory_gb em config/sovrano.json."
fi

echo "Download concluido. Verifique com: ollama list"
