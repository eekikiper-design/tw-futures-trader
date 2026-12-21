#!/usr/bin/env python3
"""抓取 FinMind USD/TWD 匯率（台銀即期中價），更新兩個快取：

- data/sgx/usdtwd_daily.csv ：近 40 日（供 monitor_spread 即時匯率）。
- data/sgx/usdtwd_full.csv  ：全歷史（供 chart_live / daily_summary / 回測 baseline）。

週期性更新用；抓取失敗時不覆寫既有快取。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv  # noqa: E402
from tw_futures.data.fx import fetch_usd_twd  # noqa: E402

CACHE = Path("data/sgx/usdtwd_daily.csv")
FULL = Path("data/sgx/usdtwd_full.csv")


def main() -> int:
    load_dotenv(ROOT / ".env")
    fx = fetch_usd_twd()  # 近 40 日
    if fx.empty:
        print("USD/TWD 抓取為空，略過", file=sys.stderr)
        return 1

    CACHE.parent.mkdir(parents=True, exist_ok=True)
    fx.to_csv(CACHE)

    # 全歷史：讀舊檔 + 併入最新 40 日（去重、keep last、排序）
    if FULL.exists():
        full = pd.read_csv(FULL, index_col=0, parse_dates=True).squeeze()
        full = full.iloc[:, 0] if full.ndim == 2 else full
        merged = pd.concat([full, fx])
        merged = merged[~merged.index.duplicated(keep="last")].sort_index()
    else:
        merged = fx
    merged.to_csv(FULL)

    print(f"USD/TWD 更新：近 {len(fx)} 筆，最新 {fx.index[-1].date()} = {fx.iloc[-1]:.4f}；"
          f"全歷史 {len(merged)} 筆 → {FULL.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
