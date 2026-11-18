#!/usr/bin/env python3
"""彙整逐 symbol 前月期貨價：date, symbol, contract, front_close, expiry。"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

FUT_DIR = Path("data/taifex/continuous")


def main() -> int:
    frames = []
    for p in sorted(FUT_DIR.glob("*.csv")):
        df = pd.read_csv(p, usecols=["date", "symbol", "contract", "close", "expiry"], parse_dates=["date", "expiry"]).dropna(subset=["close"])
        frames.append(df)
    all_df = pd.concat(frames, ignore_index=True).rename(columns={"close": "front_close"})
    all_df = all_df.sort_values(["symbol", "date"]).drop_duplicates(["symbol", "date"])
    out = Path("data/taifex/front/front_month.csv")
    out.parent.mkdir(parents=True, exist_ok=True)
    all_df.to_csv(out, index=False, encoding="utf-8")
    print(f"前月期貨價：{len(all_df)} 列，{all_df.symbol.nunique()} 檔")
    print(f"日期範圍：{all_df.date.min().date()} ~ {all_df.date.max().date()}")
    print(f"契約月份數：{all_df.expiry.nunique()}")
    print("樣本 2330:")
    print(all_df[all_df.symbol.astype(str)=='2330'].head(3).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
