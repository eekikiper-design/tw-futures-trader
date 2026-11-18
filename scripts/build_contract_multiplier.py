#!/usr/bin/env python3
"""從配股率推導個股期貨契約乘數調整（補齊期貨端 point-in-time 調整）。

規則：股票股利（配股）使乘數 2000 → 2000 × (1 + 配股率)
     配股率 = FinMind StockEarningsDistribution / 10（面額 10 元計價）
     現金股利只調整基準價，不改變乘數。
     現金減資另計（本表不涵蓋，需用 TAIFEX contract_adj）。
"""

from __future__ import annotations

import pandas as pd


def main() -> int:
    df = pd.read_csv("data/contract_adj/point_in_time_dividends.csv", dtype={"stock_id": str})
    sd = df[df["stock_dividend"] > 0].copy()
    sd["rate"] = sd["stock_dividend"] / 10.0  # 配股率（股/股）
    sd["multiplier_before"] = 2000.0
    sd["multiplier_after"] = 2000.0 * (1.0 + sd["rate"])
    sd["flag"] = ""
    sd.loc[sd["rate"] >= 1.0, "flag"] = "減資/異常配股?需查TAIFEX契約調整"
    out = sd[["stock_id", "announcement_date", "ex_date_stock", "stock_dividend", "rate", "multiplier_before", "multiplier_after", "flag"]]
    out = out.rename(columns={"ex_date_stock": "ex_date", "stock_dividend": "stock_dividend_raw"})
    out = out.sort_values(["stock_id", "ex_date"])
    out.to_csv("data/contract_adj/contract_multiplier_adjustments.csv", index=False, encoding="utf-8")
    print(f"乘數調整事件：{len(out)} 筆，涵蓋 {out.stock_id.nunique()} 檔")
    print(f"配股率分佈：min={out.rate.min():.4f} p50={out.rate.median():.4f} max={out.rate.max():.4f}")
    print("樣本：")
    for s in ["2885", "3706", "2603", "2884"]:
        sub = out[out.stock_id == s]
        if len(sub):
            r = sub.iloc[-1]
            print(f"  {s}: rate={r.rate:.4f} ({r.rate*100:.2f}%) 乘數 {r.multiplier_before:.0f} -> {r.multiplier_after:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
