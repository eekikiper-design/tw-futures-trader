#!/usr/bin/env python3
"""特徵相關性 + 落後期：法人/融資 是否領先或落後股價。"""

from __future__ import annotations

import json
import os
import urllib.request

import numpy as np
import pandas as pd
from dotenv import load_dotenv


def fetch(ds, sid, s, e, token):
    url = f"https://api.finmindtrade.com/api/v4/data?dataset={ds}&data_id={sid}&start_date={s}&end_date={e}&token={token}"
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r).get("data", [])


def build_features(sym):
    load_dotenv(".env")
    token = os.environ.get("FINMIND_TOKEN", "")
    spot = pd.read_csv(f"data/asof/prices_2015_2026/{sym}.csv", parse_dates=["date"]).set_index("date")
    inst = pd.DataFrame(fetch("TaiwanStockInstitutionalInvestorsBuySell", sym, "2015-01-01", "2026-12-31", token))
    marg = pd.DataFrame(fetch("TaiwanStockMarginPurchaseShortSale", sym, "2015-01-01", "2026-12-31", token))
    inst["net"] = inst.buy - inst.sell
    net = inst.groupby("date")["net"].sum(); net.index = pd.to_datetime(net.index)
    m = marg.set_index("date"); m.index = pd.to_datetime(m.index)
    margin = m["MarginPurchaseTodayBalance"] * 1000
    idx = sorted(set(spot.index) & set(net.index))
    f = pd.DataFrame({
        "ret": spot["close"].reindex(idx).pct_change(),
        "inst": net.reindex(idx) / spot["volume"].reindex(idx),   # 法人增減持幅度
        "margin": margin.reindex(idx).ffill().pct_change(),       # 融資增減幅度
    })
    return f.dropna()


def cross_corr(f, feature):
    """feature(t-k) vs ret(t)，k>0 代表 feature 領先 ret。"""
    out = {}
    for k in [-3, -2, -1, 0, 1, 2, 3]:
        out[k] = f["ret"].corr(f[feature].shift(k))  # shift(k): feature 在 t-k
    return out


def main():
    sym = "3661"
    f = build_features(sym)
    print(f"=== 世芯-KY(3661) 相關性分析（2015~2026，n={len(f)}）===\n")
    print("cross-correlation:  feature(t−lag) vs 漲跌(t)")
    print(f"{'lag':<6}{'法人增減持':>14}{'融資增減':>14}")
    for k in [-3, -2, -1, 0, 1, 2, 3]:
        ci = f["ret"].corr(f["inst"].shift(k))
        cm = f["ret"].corr(f["margin"].shift(k))
        lbl = f"t-{-k}" if k < 0 else (f"t+{k}" if k > 0 else "t(同)")
        print(f"{lbl:<6}{ci:>+14.3f}{cm:>+14.3f}")
    print("\n解讀：lag<0（feature在t之前）若相關顯著 → feature「領先」股價（有預測力）")
    print("      lag>0（feature在t之後）若相關顯著 → feature「落後」股價（只是反應）\n")
    # 同期 + 領先1~3日的顯著性（樣本 n ~ 2500，|r|>0.04 即顯著）
    print("同期的相關係數：")
    print(f"  法人增減持 vs 漲跌(同期) = {f['ret'].corr(f['inst']):+.3f}")
    print(f"  融資增減 vs 漲跌(同期)   = {f['ret'].corr(f['margin']):+.3f}")
    # 融資減是否預測漲（我們策略的基礎）
    mdec = (f['margin'] < 0).astype(int)
    print(f"\n融資減少日的次日平均漲跌：{f['ret'].shift(-1)[mdec==1].mean():+.3%}（樣本 {mdec.sum()}）")
    print(f"融資增加日的次日平均漲跌：{f['ret'].shift(-1)[mdec==0].mean():+.3%}")


if __name__ == "__main__":
    main()
