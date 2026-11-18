#!/usr/bin/env python3
"""VCP trade-level R:R 回測（無前視）：突破進場 + 停損 + 保本 + ATR 移動停盈。"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, "scripts")

STOCK_DIR = Path("data/asof/prices_2015_2026")


def load():
    o, h, l, c, v = {}, {}, {}, {}, {}
    for p in STOCK_DIR.glob("*.csv"):
        df = pd.read_csv(p, usecols=["date", "open", "high", "low", "close", "volume"], parse_dates=["date"]).dropna(subset=["open", "high", "low", "close"])
        if df.empty:
            continue
        s = p.stem; x = df.set_index("date")
        o[s] = x["open"]; h[s] = x["high"]; l[s] = x["low"]; c[s] = x["close"]; v[s] = x["volume"]
    return pd.DataFrame(o).sort_index(), pd.DataFrame(h).sort_index(), pd.DataFrame(l).sort_index(), pd.DataFrame(c).sort_index(), pd.DataFrame(v).sort_index()


def strict_setup(close, high, low, vol):
    ma50 = close.rolling(50).mean(); ma150 = close.rolling(150).mean(); ma200 = close.rolling(200).mean()
    trend = (close > ma50) & (ma50 > ma150) & (ma150 > ma200) & (ma50 > ma50.shift(5)) & (ma200 > ma200.shift(20))
    r10 = (high.rolling(10).max() - low.rolling(10).min()) / low.rolling(10).min()
    r20 = (high.rolling(20).max() - low.rolling(20).min()) / low.rolling(20).min()
    r60 = (high.rolling(60).max() - low.rolling(60).min()) / low.rolling(60).min()
    contraction = (r60 > r20) & (r20 > r10) & (r10 < 0.12)
    v10 = vol.rolling(10).mean(); v50 = vol.rolling(50).mean()
    dry = v10 < v50 * 0.8
    pivot = high.rolling(10).max().shift(1)
    breakout = (close > pivot) & (vol > v50 * 1.5)
    return trend & contraction & dry & breakout


def atr_series(high, low, close, w=14):
    prev = close.shift(1)
    tr = pd.concat([high - low, (high - prev).abs(), (low - prev).abs()], axis=1).max(axis=1)
    return tr.rolling(w, min_periods=w).mean()


def main(stop_pct=0.05, cost_bps=10, max_hold=60) -> int:
    o, h, l, c, v = load()
    setup = strict_setup(c, h, l, v)
    S = list(c.columns)
    res = []
    for s in S:
        oo = o[s].values; hh = h[s].values; ll = l[s].values; cc = c[s].values; aa = atr_series(h[s], l[s], c[s]).values; ss = setup[s].values
        n = len(cc)
        for d in range(n - 1):
            if not ss[d] or np.isnan(oo[d + 1]):
                continue
            entry = oo[d + 1]
            stop = entry * (1 - stop_pct)
            risk = entry - stop
            if risk <= 0 or np.isnan(aa[d + 1]):
                continue
            breakeven = False; trail = stop; exit_px = None
            for j in range(d + 1, min(d + 1 + max_hold, n)):
                if ll[j] <= trail:
                    exit_px = trail; break
                if cc[j] >= entry + risk:
                    breakeven = True
                if breakeven and np.isfinite(aa[j]):
                    trail = max(trail, cc[j] - 3 * aa[j])
            if exit_px is None:
                exit_px = cc[min(d + max_hold, n - 1)]
            r = (exit_px - entry) / risk
            cost_r = (entry + exit_px) * cost_bps / 1e4 / risk
            res.append(r - cost_r)
    res = np.array(res)
    wins = res[res > 0]; losses = res[res <= 0]
    pf = wins.sum() / abs(losses.sum()) if len(losses) and losses.sum() != 0 else float('inf')
    print(f"stop={stop_pct:.0%} cost={cost_bps}bps max_hold={max_hold}")
    print(f"trades={len(res)} win_rate={np.mean(res>0):.3f} mean_R={np.mean(res):.3f} median_R={np.median(res):.3f}")
    print(f"avg_win={wins.mean() if len(wins) else 0:.3f}R avg_loss={losses.mean() if len(losses) else 0:.3f}R profit_factor={pf:.2f}")
    return 0


if __name__ == "__main__":
    import sys
    for stop in (0.05, 0.07):
        for cost in (10, 50):
            main(stop_pct=stop, cost_bps=cost)
            print()
    raise SystemExit(0)
