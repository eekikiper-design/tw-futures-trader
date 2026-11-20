#!/usr/bin/env python3
"""VCP 依族群回測：各 sector 的訊號數、勝率、平均報酬。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


def setup_bk(close, high, low, vol, bk=1.2):
    ma50 = close.rolling(50).mean(); ma150 = close.rolling(150).mean(); ma200 = close.rolling(200).mean()
    trend = (close > ma50) & (ma50 > ma150) & (ma150 > ma200) & (ma50 > ma50.shift(5)) & (ma200 > ma200.shift(20))
    r10 = (high.rolling(10).max() - low.rolling(10).min()) / low.rolling(10).min()
    r20 = (high.rolling(20).max() - low.rolling(20).min()) / low.rolling(20).min()
    r60 = (high.rolling(60).max() - low.rolling(60).min()) / low.rolling(60).min()
    contraction = (r60 > r20) & (r20 > r10) & (r10 < 0.12)
    v10 = vol.rolling(10).mean(); v50 = vol.rolling(50).mean()
    dry = v10 < v50 * 0.8
    pivot = high.rolling(10).max().shift(1)
    breakout = (close > pivot) & (vol > v50 * bk)
    return trend & contraction & dry & breakout


def main() -> int:
    uni = pd.read_csv("data/asof/universe.csv", dtype={"symbol": str}).set_index("symbol")
    sectors = {}
    for p in Path("data/asof/prices_2015_2026").glob("*.csv"):
        sym = p.stem
        if sym not in uni.index:
            continue
        df = pd.read_csv(p, parse_dates=["date"]).set_index("date")
        if len(df) < 250:
            continue
        sector = uni.loc[sym, "sector"]
        sig = setup_bk(df.close, df.high, df.low, df.volume)
        o = df.open.values; l = df.low.values; c = df.close.values
        n = len(df)
        trades = []
        for d in range(n - 1):
            if not sig.iloc[d] or not np.isfinite(o[d + 1]) or o[d + 1] <= 0:
                continue
            entry = o[d + 1]; stop = entry * 0.95
            exit_px = None
            for j in range(d + 1, min(d + 1 + 180, n)):
                if l[j] <= stop:
                    exit_px = stop; break
            if exit_px is None:
                exit_px = c[min(d + 180, n - 1)]
            trades.append((exit_px - entry) / entry)
        sectors.setdefault(sector, []).extend(trades)

    print(f"{'族群':<16}{'訊號數':>6}{'平均報酬':>10}{'勝率':>8}{'中位':>8}")
    rows = []
    for s, t in sorted(sectors.items(), key=lambda x: -len(x[1])):
        r = np.array(t)
        rows.append((s, len(t), r.mean(), np.mean(r > 0), np.median(r)))
    for s, n, mean, win, med in rows:
        print(f"{s:<16}{n:>6}{mean:>+10.2%}{win:>8.0%}{med:>+8.2%}")
    print(f"\n總訊號數：{sum(len(t) for _, t in sectors.items())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
