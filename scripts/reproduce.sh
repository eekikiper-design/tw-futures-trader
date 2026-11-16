#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
VENV_PATH="${VENV_PATH:-../.venv}"
if [ ! -x "$VENV_PATH/bin/python" ]; then
  echo "venv 不存在，先跑 scripts/bootstrap.sh" >&2
  exit 1
fi
echo "== tests =="
"$VENV_PATH/bin/python" -m pytest -q
echo "== doctor =="
"$VENV_PATH/bin/python" -m tw_futures doctor || true
echo "== config =="
"$VENV_PATH/bin/python" -m tw_futures.project_config
echo "== data manifest =="
"$VENV_PATH/bin/python" scripts/build_data_manifest.py
echo "== data health =="
"$VENV_PATH/bin/python" scripts/data_steward.py --asof "$(date +%F)" || true
if [ "${1:-}" = "--data" ]; then
  echo "== data rebuild =="
  echo "需要 FINMIND_TOKEN 的步驟請先設定 .env"
  "$VENV_PATH/bin/python" scripts/taifex_download.py --start 2015-01-01 --end "$(date +%F)"
  "$VENV_PATH/bin/python" scripts/index_futures_continuous.py
  "$VENV_PATH/bin/python" scripts/taifex_continuous.py
  "$VENV_PATH/bin/python" scripts/futures_liquidity.py
  "$VENV_PATH/bin/python" scripts/build_asof_universe.py
  "$VENV_PATH/bin/python" scripts/asof_leaders.py
  "$VENV_PATH/bin/python" scripts/finmind_market.py
fi
echo "reproduce 完成"
