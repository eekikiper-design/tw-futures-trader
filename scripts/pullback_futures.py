#!/usr/bin/env python3
"""回踩開盤價短線：期貨成本 + 固定目標 vs 移動停利。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

FUTS = ["2330", "2454", "2317", "2382", "2882", "2881", "1101", "2002"]
PULLBACK = 0.005
COST = 0.0006   # 期貨來回成本 0.06%


def load(sym):
    p = Path(f"data/intraday/{sym}_fut_1min.csv")
    if not p.exists():
        return None
    df = pd.read_csv(p, parse_dates=["time"]).set_index("time")
    c5 = df.close.resample("5min").last().dropna()
    return c5.between_time("08:45", "13:45")


def fixed_target(bars, entry, target, stop):
    for px in bars:
        if px >= entry * (1 + target):
            return target
        if px <= entry * (1 - stop):
            return -stop
    return bars[-1] / entry - 1


def trailing(bars, entry, initial_stop, trail):
    peak = entry
    stop_level = entry * (1 - initial_stop)
    for px in bars:
        peak = max(peak, px)
        stop_level = max(stop_level, peak * (1 - trail))  # 移動停利（只上移）
        if px <= stop_level:
            return px / entry - 1
    return bars[-1] / entry - 1


def collect():
    days = []
    for sym in FUTS:
        c5 = load(sym)
        if c5 is None:
            continue
        for d, g in c5.groupby(c5.index.date):
            if d.year not in (2024, 2025, 2026) or len(g) < 55:
                continue
            g = g.iloc[:60]
            open_ = g.iloc[0]
            morning = g.iloc[:24]
            if morning.min() >= open_ * (1 - PULLBACK):
                continue
            entry = morning.min()
            pos = morning.values.argmin()
            days.append((sym, d, g.iloc[pos + 1:].values, entry))
    return days


def main() -> int:
    days = collect()
    print(f"回踩樣本（期貨）：{len(days)} 天\n")
    print(f"{'策略':<22}{'勝率':>8}{'平均報酬':>10}{'淨期望(扣0.06%)':>14}")
    for name, fn in [
        ("固定 +0.5%/-1.0%", lambda b, e: fixed_target(b, e, 0.005, 0.01)),
        ("固定 +0.3%/-1.0%", lambda b, e: fixed_target(b, e, 0.003, 0.01)),
        ("固定 +1.0%/-1.0%", lambda b, e: fixed_target(b, e, 0.01, 0.01)),
        ("移動停利 停1% 軌0.3%", lambda b, e: trailing(b, e, 0.01, 0.003)),
        ("移動停利 停1% 軌0.5%", lambda b, e: trailing(b, e, 0.01, 0.005)),
        ("移動停利 停1% 軌0.8%", lambda b, e: trailing(b, e, 0.01, 0.008)),
    ]:
        rets = []
        for (sym, d, bars, entry) in days:
            rets.append(fn(bars, entry))
        r = np.array(rets)
        win = np.mean(r > 0)
        net = r.mean() - COST
        print(f"{name:<22}{win:>8.0%}{r.mean():>+10.3%}{net:>+14.3%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
