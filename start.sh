#!/usr/bin/env bash
# Copyright © 2026 Christopher Chanquet — SOVRANO.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="$ROOT/.venv/bin/python"

if [ ! -x "$PYTHON" ]; then
  echo "Ambiente virtual ausente; executando install.sh..."
  "$ROOT/install.sh"
fi

export PYTHONPATH="$ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONIOENCODING="utf-8"
cd "$ROOT"
exec "$PYTHON" -m sovrano.cli serve "$@"
