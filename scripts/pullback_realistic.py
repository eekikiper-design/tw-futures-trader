#!/usr/bin/env python3
"""回踩短線「現實版」：反彈確認進場 + 5分K高低點 + 移動停利 + IS/OOS。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

FUTS = ["2330", "2317", "2382", "2454"]  # 流動性好的個股期貨
PULLBACK = 0.005
CONFIRM = 0.001   # 反彈 +0.1% 確認
COST = 0.0006     # 期貨來回 0.06%


def load_ohlc(sym):
    p = Path(f"data/intraday/{sym}_fut_1min.csv")
    if not p.exists():
        return None
    df = pd.read_csv(p, parse_dates=["time"]).set_index("time")
    ohlc = df.close.resample("5min").ohlc().dropna()
    ohlc.columns = ["open", "high", "low", "close"]
    return ohlc.between_time("08:45", "13:45")


def trailing(bars, entry_idx, entry_px, initial_stop, trail):
    peak = entry_px
    stop_level = entry_px * (1 - initial_stop)
    for j in range(entry_idx, len(bars)):
        high = bars.iloc[j]["high"]; low = bars.iloc[j]["low"]
        peak = max(peak, high)
        stop_level = max(stop_level, peak * (1 - trail))
        if low <= stop_level:
            return stop_level / entry_px - 1, j
    return bars.iloc[-1]["close"] / entry_px - 1, len(bars) - 1


def run(trail, initial_stop=0.01):
    trades = []
    for sym in FUTS:
        ohlc = load_ohlc(sym)
        if ohlc is None:
            continue
        for d, g in ohlc.groupby(ohlc.index.date):
            if d.year not in (2024, 2025, 2026) or len(g) < 55:
                continue
            g = g.iloc[:60]
            morning = g.iloc[:24]
            open_ = morning.iloc[0]["open"]
            low_idx = morning["low"].idxmin()
            morning_low = morning["low"].min()
            if morning_low >= open_ * (1 - PULLBACK):
                continue
            # 反彈 +0.1% 確認後進場
            entry_px = morning_low * (1 + CONFIRM)
            entry_bar = None
            pos = g.index.get_loc(low_idx)
            for j in range(pos + 1, len(g)):
                if g.iloc[j]["high"] >= entry_px:
                    entry_bar = j; break
            if entry_bar is None:
                continue
            ret, exit_bar = trailing(g, entry_bar, entry_px, initial_stop, trail)
            trades.append((sym, d, ret))
    return trades


def report(trades, label):
    if not trades:
        print(f"{label}: 無交易"); return
    r = np.array([t[2] for t in trades])
    win = np.mean(r > 0)
    net = r.mean() - COST
    n = len(r)
    print(f"{label}: n={n} 勝率={win:.0%} 平均報酬={r.mean():+.3%} 淨期望={net:+.3%}")


def main() -> int:
    for trail in [0.005, 0.008]:
        trades = run(trail)
        is_ = [t for t in trades if t[1].year <= 2025]
        oos = [t for t in trades if t[1].year >= 2026]
        print(f"\n=== 移動停利 軌{trail:.1%}（停損1%，反彈確認進場）===")
        report(is_, "IS  2024~2025")
        report(oos, "OOS 2026")
        report(trades, "全部")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
