#!/usr/bin/env bash
# Copyright © 2026 Christopher Chanquet — SOVRANO.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$ROOT/.venv"
VENV_PYTHON="$VENV/bin/python"
LOCAL_UV="$ROOT/.tools/uv/uv"

resolve_uv() {
  if [ -x "$LOCAL_UV" ]; then
    printf '%s\n' "$LOCAL_UV"
    return
  fi
  command -v uv || true
}

UV="$(resolve_uv)"
if [ ! -x "$VENV_PYTHON" ]; then
  PYTHON_VERSION="${SOVRANO_PYTHON:-3.12}"
  if [ -n "$UV" ]; then
    echo "Criando ambiente virtual com uv (Python $PYTHON_VERSION)..."
    "$UV" venv "$VENV" --python "$PYTHON_VERSION"
  else
    echo "Criando ambiente virtual com python3..."
    python3 -m venv "$VENV"
  fi
fi

cd "$ROOT"
if [ -n "$UV" ]; then
  echo "Instalando dependencias com uv..."
  "$UV" pip install --python "$VENV_PYTHON" -e ".[dev]"
else
  echo "Instalando dependencias com pip..."
  "$VENV_PYTHON" -m pip install --upgrade pip
  "$VENV_PYTHON" -m pip install -e ".[dev]"
fi

echo
echo "SOVRANO Claud instalado com sucesso."
echo "Proximos passos:"
echo "  1. Copie .env.example para .env e ajuste o necessario (nunca versione o .env)."
echo "  2. Opcional e sob autorizacao explicita: ./download-models.sh --approve"
echo "  3. Inicie o servidor: ./start.sh"
