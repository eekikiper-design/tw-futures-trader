#!/usr/bin/env python3
"""趨勢中的回踩進場：回踩翻轉率 + R:R，比較 上升趨勢 vs 無條件。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

# 有日內 1分K 的標的（現貨較完整）
STOCKS = ["2330", "2454", "2317", "2382", "2882", "2881", "1101", "2002", "3661"]
PULLBACK = 0.005   # 回踩 ≥ 0.5%
STOP = 0.005       # 停損 0.5%


def daily_series(sym):
    p = Path(f"data/asof/prices_2015_2026/{sym}.csv")
    d = pd.read_csv(p, parse_dates=["date"]).set_index("date")
    return d.close


def intraday(sym):
    p = Path(f"data/intraday/{sym}_spot_1min.csv")
    if not p.exists():
        return pd.DataFrame()
    df = pd.read_csv(p, parse_dates=["time"]).set_index("time")
    return df.close.resample("5min").last().dropna()


def main() -> int:
    rows = []
    for sym in STOCKS:
        daily = daily_series(sym)
        ma20 = daily.rolling(20).mean()
        trend = (daily > ma20).shift(1)  # 昨日收盤 > 昨日20MA（無前視）
        c5 = intraday(sym)
        if c5.empty:
            continue
        for d, g in c5.groupby(c5.index.date):
            if d.year not in (2024, 2025, 2026):
                continue
            sess = g.between_time("09:00", "13:30") if sym != "TXF" else g.between_time("08:45", "13:45")
            if len(sess) < 50:
                continue
            open_ = sess.iloc[0]
            morning_low = sess.iloc[:24].min()  # 前 2 小時低點
            close_ = sess.iloc[-1]
            pullback = morning_low < open_ * (1 - PULLBACK)
            if not pullback:
                continue
            reversal = close_ > morning_low
            rr = (close_ - morning_low) / (morning_low * STOP)  # R:R = 漲幅/0.5%
            t = trend.loc[trend.index.date == d]
            tr = float(t.iloc[0]) if len(t) else np.nan
            rows.append({"symbol": sym, "date": d, "trend_up": tr, "reversal": reversal, "rr": rr})
    R = pd.DataFrame(rows).dropna(subset=["trend_up"])
    up = R[R.trend_up == True]; dn = R[R.trend_up == False]
    print(f"回踩樣本（回檔≥0.5%）：{len(R)} 天")
    for name, g in [("上升趨勢", up), ("非上升趨勢", dn), ("全部", R)]:
        if len(g):
            print(f"  {name:<8}: n={len(g):>4} 翻轉率={g.reversal.mean():.1%} 平均R:R={g.rr.mean():.2f} 中位R:R={g.rr.median():.2f} R:R≥2佔比={(g.rr>=2).mean():.1%}")
    # 再細分：上升趨勢且回踩更深（≥1%）
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
