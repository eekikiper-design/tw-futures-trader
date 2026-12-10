#!/usr/bin/env python3
"""盤後一次性抓取：TAIFEX + FinMind + 重建連續合約/流動性/調整。"""

from __future__ import annotations

import subprocess
import sys
from datetime import date
from pathlib import Path

PY = sys.executable
ROOT = Path(__file__).resolve().parents[1]


def run(args: list[str]) -> None:
    print("+", " ".join(args))
    subprocess.run([PY, *args], cwd=ROOT, check=True)


def main() -> int:
    today = date.today()
    month_start = today.replace(day=1)
    run(["scripts/taifex_download.py", "--start", month_start.isoformat(), "--end", today.isoformat(), "--force"])
    run(["scripts/index_futures_continuous.py", "--codes", "TE,TF,TX,MTX,T5F,GTF,XIF,TMF"])
    run(["scripts/taifex_continuous.py"])
    run(["scripts/futures_liquidity.py"])
    run(["scripts/finmind_market.py", "--end", today.isoformat()])
    run(["scripts/fetch_fx_rate.py"])
    run(["scripts/fetch_trading_calendar.py"])
    run(["scripts/taifex_continuous_adjusted.py"])
    run(["scripts/gap_check.py"])
    run(["scripts/data_steward.py", "--asof", today.isoformat()])
    print("daily data fetch complete:", today.isoformat())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
