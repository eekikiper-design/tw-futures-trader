#!/usr/bin/env python3
"""回踩到 20MA 支撐的買點：反彈率 + R:R（上升趨勢中）。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

STOCKS = ["2330", "2454", "2317", "2382", "2882", "2881", "1101", "2002", "3661"]
TOUCH = 0.003   # 回踩到 MA 上方 0.3% 內視為觸及
STOP = 0.005    # 停損 0.5%


def intraday(sym):
    p = Path(f"data/intraday/{sym}_spot_1min.csv")
    if not p.exists():
        return pd.DataFrame()
    df = pd.read_csv(p, parse_dates=["time"]).set_index("time")
    return df.close.resample("5min").last().dropna()


def main() -> int:
    rows = []
    for sym in STOCKS:
        daily = pd.read_csv(f"data/asof/prices_2015_2026/{sym}.csv", parse_dates=["date"]).set_index("date")["close"]
        ma20 = daily.rolling(20).mean()
        support = ma20.shift(1)                      # 昨日 20MA = 今日支撐
        up = (daily > ma20).shift(1)                 # 昨收 > 昨日20MA（上升趨勢）
        c5 = intraday(sym)
        if c5.empty:
            continue
        for d, g in c5.groupby(c5.index.date):
            if d.year not in (2024, 2025, 2026):
                continue
            sess = g.between_time("09:00", "13:30")
            if len(sess) < 50:
                continue
            sup = support.loc[support.index.date == d]
            u = up.loc[up.index.date == d]
            if not len(sup) or np.isnan(sup.iloc[0]) or not len(u):
                continue
            s = float(sup.iloc[0]); is_up = bool(u.iloc[0])
            open_ = sess.iloc[0]; low = sess.min(); close_ = sess.iloc[-1]
            # 回踩到 20MA：開盤在支撐上方，盤中回踩到支撐附近
            touch = (open_ > s) and (low <= s * (1 + TOUCH))
            if not touch:
                continue
            rebound = close_ > s                            # 收盤站回支撐
            rr = (close_ - s) / (s * STOP)                  # 進場=支撐、停損0.5%、目標=收盤
            rows.append({"symbol": sym, "date": d, "trend_up": is_up, "rebound": rebound, "rr": rr})
    R = pd.DataFrame(rows)
    up = R[R.trend_up == True]; dn = R[R.trend_up == False]
    print(f"回踩到 20MA 樣本：{len(R)} 天")
    for name, g in [("上升趨勢", up), ("非上升趨勢", dn), ("全部", R)]:
        if len(g):
            print(f"  {name:<8}: n={len(g):>4} 反彈率={g.rebound.mean():.1%} 平均R:R={g.rr.mean():.2f} 中位R:R={g.rr.median():.2f} R:R≥2佔比={(g.rr>=2).mean():.1%} R:R>0佔比={(g.rr>0).mean():.1%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
