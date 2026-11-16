#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
PYTHON_BIN="${PYTHON_BIN:-python3.9}"
VENV_PATH="${VENV_PATH:-../.venv}"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "找不到 $PYTHON_BIN；請先安裝 Python 3.9" >&2
  exit 1
fi
if [ ! -x "$VENV_PATH/bin/python" ]; then
  "$PYTHON_BIN" -m venv "$VENV_PATH"
fi
"$VENV_PATH/bin/python" -m pip install --upgrade pip
if [ -f requirements.lock ]; then
  "$VENV_PATH/bin/pip" install -r requirements.lock
else
  "$VENV_PATH/bin/pip" install -r requirements.txt
fi
"$VENV_PATH/bin/pip" install -e .
if [ ! -f .env ] && [ -f .env.example ]; then
  cp .env.example .env
  chmod 600 .env
  echo "已建立 .env（請填入 token；不要 commit）"
fi
"$VENV_PATH/bin/python" -m tw_futures.project_config || true
"$VENV_PATH/bin/python" -m tw_futures doctor || true
echo "bootstrap 完成：$VENV_PATH"
