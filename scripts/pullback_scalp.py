#!/usr/bin/env python3
"""回踩開盤價 → 低 R:R 高勝率短線（小目標、大停損）。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

STOCKS = ["2330", "2454", "2317", "2382", "2882", "2881", "1101", "2002", "3661"]
PULLBACK = 0.005
COST = 0.006  # 來回成本 0.6%


def intraday(sym):
    p = Path(f"data/intraday/{sym}_spot_1min.csv")
    if not p.exists():
        return None
    df = pd.read_csv(p, parse_dates=["time"]).set_index("time")
    return df.close.resample("5min").last().dropna()


def simulate(sess, target, stop):
    """找前2小時低點，買在低點，追蹤目標/停損。"""
    open_ = sess.iloc[0]
    morning = sess.iloc[:24]
    if morning.min() >= open_ * (1 - PULLBACK):
        return None
    low_idx = morning.idxmin()
    entry = morning.min()
    pos = sess.index.get_loc(low_idx)
    bars = sess.iloc[pos + 1:]
    for ts, px in bars.items():
        if px >= entry * (1 + target):   # 先判斷是否已達目標
            # 若同一根同時碰停損，保守算停損
            pass
    # 用 high/low 較精確：改用逐根高低（這裡只有 close，用 close 近似）
    for j in range(pos + 1, len(sess)):
        px = sess.iloc[j]
        if px >= entry * (1 + target):
            return target
        if px <= entry * (1 - stop):
            return -stop
    return sess.iloc[-1] / entry - 1   # 持有到收盤


def main() -> int:
    all_days = {}
    for sym in STOCKS:
        c5 = intraday(sym)
        if c5 is None:
            continue
        for d, g in c5.groupby(c5.index.date):
            if d.year not in (2024, 2025, 2026):
                continue
            sess = g.between_time("09:00", "13:30")
            if len(sess) < 50:
                continue
            all_days[(sym, d)] = sess
    print(f"可用交易日：{len(all_days)}\n")
    print(f"{'目標/停損':<12}{'交易數':>8}{'勝率':>8}{'平均報酬':>10}{'淨期望(扣0.6%)':>14}")
    for target, stop in [(0.005, 0.01), (0.003, 0.01), (0.005, 0.005), (0.01, 0.01)]:
        rets = []
        for (sym, d), sess in all_days.items():
            r = simulate(sess, target, stop)
            if r is not None:
                rets.append(r)
        r = np.array(rets)
        if len(r) == 0:
            continue
        win = np.mean(r > 0)
        net = r.mean() - COST
        print(f"+{target:.1%}/-{stop:.1%}{len(r):>8}{win:>8.0%}{r.mean():>+10.3%}{net:>+14.3%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
