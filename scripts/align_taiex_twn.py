#!/usr/bin/env python3
"""對齊台指期(TXF)與富台指(TWN)分鐘資料，算分鐘級價差。

台指期 = 加權指數（台幣），資料 data/intraday/TXF_1min.csv（time,close）
富台指 = 富時台灣（美元），資料 data/sgx/twn_minute.csv（ts,...,close,...）
匯率 = USD/TWD（日頻，yfinance）

價差 = log(TXF) − log(TWN×USD/TWD)
"""

from __future__ import annotations

import pandas as pd
import numpy as np
import yfinance as yf


def main() -> int:
    # 台指期（台幣）
    txf = pd.read_csv("data/intraday/TXF_1min.csv", parse_dates=["time"])
    txf = txf.set_index("time")["close"]

    # 富台指（美元）
    twn = pd.read_csv("data/sgx/twn/twn_1min.csv", parse_dates=["ts"])
    twn = twn.set_index("ts")["close"]

    # 匯率 USD/TWD（日頻）
    fx = yf.Ticker("TWD=X").history(period="1y")["Close"]
    fx.index = fx.index.tz_localize(None).normalize()

    # 富台指換台幣（用日頻匯率，一天內視為常數）
    fx_map = fx.reindex(twn.index.normalize().unique(), method="ffill")
    twn_daily_fx = twn.index.normalize().map(fx_map)
    twn_twd = twn * twn_daily_fx.values

    # 對齊（兩者共同時間戳）
    both = pd.concat([txf, twn_twd], axis=1, join="inner").dropna()
    both.columns = ["txf", "twn_twd"]

    # 分鐘級價差（log）
    spread = np.log(both.txf) - np.log(both.twn_twd)

    print(f"=== 台指期 vs 富台指 分鐘級價差 ===")
    print(f"對齊後 {len(both)} 根分鐘，{both.index[0]} ~ {both.index[-1]}")
    print(f"價差 平均 {spread.mean():+.4f}｜std {spread.std():.4f}")
    print(f"價差 範圍 {spread.min():+.4f} ~ {spread.max():+.4f}")

    # 分鐘級價差變化（每分鐘變動）
    dsp = spread.diff().dropna()
    print(f"\n每分鐘價差變動 std: {dsp.std():.5f}")
    print(f"每分鐘價差變動範圍: {dsp.min():+.4f} ~ {dsp.max():+.4f}")

    # 分時段（日盤 vs 夜盤）
    h = both.index.hour
    day_mask = (h >= 8) & (h <= 13)
    night_mask = (h >= 15) | (h <= 5)
    print(f"\n日盤(08-13)價差 std: {spread[day_mask].std():.4f}")
    print(f"夜盤(15-05)價差 std: {spread[night_mask].std():.4f}")

    # 保存價差（供後續回測）
    spread.to_csv("data/sgx/taiex_twn_spread_minute.csv", header=["spread"])
    print(f"\n價差已存 data/sgx/taiex_twn_spread_minute.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
