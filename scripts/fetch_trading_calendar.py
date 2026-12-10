#!/usr/bin/env python3
"""抓取台灣市場交易日曆（FinMind TaiwanStockTradingDate），寫入 data/market_trading_dates.csv。

供價差監控（monitor_spread.py）判斷週末與休市假日，也納入 daily_data_fetch 每日更新。
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv  # noqa: E402
from tw_futures.data.calendar import fetch_trading_dates, save_cache  # noqa: E402


def main() -> int:
    load_dotenv(ROOT / ".env")
    this_year = date.today().year
    start = f"{this_year}-01-01"
    end = f"{this_year + 1}-12-31"
    dates = fetch_trading_dates(start, end)
    p = save_cache(dates)
    print(f"交易日曆更新完成：{len(dates)} 個交易日（{start} ~ {end}）→ {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
