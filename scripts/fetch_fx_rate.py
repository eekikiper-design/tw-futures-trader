#!/usr/bin/env python3
"""抓取 FinMind USD/TWD 匯率（台銀即期中價），寫入 data/sgx/usdtwd_daily.csv。

供價差監控（monitor_spread.py）讀取，也納入 daily_data_fetch 每日更新。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv  # noqa: E402
from tw_futures.data.fx import fetch_usd_twd  # noqa: E402

CACHE = Path("data/sgx/usdtwd_daily.csv")


def main() -> int:
    load_dotenv(ROOT / ".env")
    fx = fetch_usd_twd()
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    fx.to_csv(CACHE)
    print(f"USD/TWD 匯率更新完成：{len(fx)} 筆，最後 {fx.index[-1].date()} = {fx.iloc[-1]:.4f} → {CACHE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
