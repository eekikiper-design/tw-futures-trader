#!/usr/bin/env python3
"""訊號 2：投信/外資連買 + 融資餘額遞減（籌碼集中），測後續報酬。"""

from __future__ import annotations

import json
import os
import time
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
from dotenv import load_dotenv


STOCKS = ["3661", "3017", "3533", "5269", "3406", "6510"]


def fetch(ds, sid, start, end, token):
    url = f"https://api.finmindtrade.com/api/v4/data?dataset={ds}&data_id={sid}&start_date={start}&end_date={end}&token={token}"
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r).get("data", [])


def main() -> int:
    load_dotenv(".env")
    token = os.environ.get("FINMIND_TOKEN", "")
    rows = []
    for sym in STOCKS:
        inst = fetch("TaiwanStockInstitutionalInvestorsBuySell", sym, "2015-01-01", "2026-12-31", token)
        marg = fetch("TaiwanStockMarginPurchaseShortSale", sym, "2015-01-01", "2026-12-31", token)
        # 法人買賣超：按 name 分 外資/投信
        inst_df = pd.DataFrame(inst)
        if inst_df.empty:
            continue
        inst_df["net"] = inst_df.buy - inst_df.sell
        pivot = inst_df.pivot_table(index="date", columns="name", values="net", aggfunc="sum").fillna(0)
        pivot.index = pd.to_datetime(pivot.index)
        foreign = pivot.get("Foreign_Investor", pd.Series(0, index=pivot.index))
        trust = pivot.get("Investment_Trust", pd.Series(0, index=pivot.index))
        # 融資餘額
        mdf = pd.DataFrame(marg).set_index("date") if marg else pd.DataFrame()
        if not mdf.empty: mdf.index = pd.to_datetime(mdf.index)
        margin = mdf["MarginPurchaseTodayBalance"] if "MarginPurchaseTodayBalance" in mdf.columns else pd.Series(dtype=float)
        # 現貨價
        spot = pd.read_csv(f"data/asof/prices_2015_2026/{sym}.csv", parse_dates=["date"]).set_index("date")["close"]
        idx = sorted(set(pivot.index) & set(spot.index))
        f = pd.DataFrame({"trust": trust.reindex(idx).fillna(0), "foreign": foreign.reindex(idx).fillna(0), "spot": spot.reindex(idx).ffill()})
        f["margin"] = margin.reindex(idx).ffill() if len(margin) else np.nan
        # 訊號：投信或外資連買3日 且 融資連減3日
        tb = (f.trust > 0); fb = (f.foreign > 0)
        tbuy = tb & tb.shift(1) & tb.shift(2)
        fbuy = fb & fb.shift(1) & fb.shift(2)
        mdec = (f.margin < f.margin.shift(1)) & (f.margin.shift(1) < f.margin.shift(2))
        f["sig"] = (tbuy | fbuy) & mdec
        for n in (5, 10, 20):
            f[f"fwd{n}"] = f.spot.shift(-n-1) / f.spot.shift(-1) - 1  # 訊號次日才能交易（收盤後公布）
        rows.append(f[["sig", "trust", "foreign", "margin", "fwd5", "fwd10", "fwd20"]].assign(symbol=sym))
    allf = pd.concat(rows)
    allf.to_csv("reports/signal2_institutional.csv", index=True)
    base = allf.dropna(subset=["fwd10"])
    sig = allf[allf.sig].dropna(subset=["fwd10"])
    print(f"樣本 {len(base)}，訊號(連買+融資減3日) {len(sig)} 天")
    for col in ["fwd5", "fwd10", "fwd20"]:
        print(f"  {col}: 訊號 {sig[col].mean():+.3%}(命中{np.mean(sig[col]>0):.0%}) vs 基準 {base[col].mean():+.3%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
