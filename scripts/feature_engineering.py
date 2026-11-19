#!/usr/bin/env python3
"""特徵工程：2025 每日 → 漲跌幅度 | 法人增減持幅度 | 融資增減幅度。"""

from __future__ import annotations

import json
import os
import urllib.request

import pandas as pd
from dotenv import load_dotenv


def fetch(ds, sid, s, e, token):
    url = f"https://api.finmindtrade.com/api/v4/data?dataset={ds}&data_id={sid}&start_date={s}&end_date={e}&token={token}"
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r).get("data", [])


def build(sym, year=2025):
    load_dotenv(".env")
    token = os.environ.get("FINMIND_TOKEN", "")
    spot = pd.read_csv(f"data/asof/prices_2015_2026/{sym}.csv", parse_dates=["date"]).set_index("date")
    inst = pd.DataFrame(fetch("TaiwanStockInstitutionalInvestorsBuySell", sym, f"{year}-01-01", f"{year}-12-31", token))
    marg = pd.DataFrame(fetch("TaiwanStockMarginPurchaseShortSale", sym, f"{year}-01-01", f"{year}-12-31", token))
    if inst.empty:
        return None
    inst["net"] = inst.buy - inst.sell
    net = inst.groupby("date")["net"].sum()  # 法人買賣超(股)
    net.index = pd.to_datetime(net.index)
    m = marg.set_index("date") if not marg.empty else pd.DataFrame()
    if not m.empty:
        m.index = pd.to_datetime(m.index)
        margin = m["MarginPurchaseTodayBalance"] * 1000  # 張 → 股
    else:
        margin = pd.Series(dtype=float)
    idx = sorted(set(spot.index) & set(net.index))
    f = pd.DataFrame({
        "漲跌幅度": spot["close"].reindex(idx).pct_change(),
        "法人買賣超(股)": net.reindex(idx),
        "融資餘額(股)": margin.reindex(idx).ffill() if len(margin) else pd.Series(index=idx),
    })
    f["成交量(股)"] = spot["volume"].reindex(idx)
    f["法人增減持幅度"] = f["法人買賣超(股)"] / f["成交量(股)"]      # 法人買賣超佔成交比
    f["融資增減幅度"] = f["融資餘額(股)"].pct_change()               # 融資餘額日增減
    out = f[["漲跌幅度", "法人增減持幅度", "融資增減幅度"]].copy()
    return out


if __name__ == "__main__":
    sym = "3661"
    out = build(sym, 2025)
    out.to_csv(f"reports/features_{sym}_2025.csv", encoding="utf-8-sig")
    print(f"=== 世芯-KY(3661) 2025 特徵表：{len(out)} 個交易日 ===\n")
    pd.set_option("display.float_format", lambda x: f"{x:+.4f}")
    print("前 12 列：")
    print(out.head(12).to_string())
    print("\n後 5 列：")
    print(out.tail(5).to_string())
    print(f"\n統計摘要：")
    print(out.describe().T[["mean", "std", "min", "max"]].to_string())
