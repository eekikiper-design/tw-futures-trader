#!/usr/bin/env python3
"""VCP 出場方式研究：ATR 移動止盈 vs 跌破 10 日均線；並分析被掃出後續漲幅。"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, "scripts")
from vcp_trade_rr import atr_series, load, strict_setup


def simulate_trade(o, h, l, c, atr, ma10, ma20, d, stop_pct=0.05, cost_bps=10, max_hold=60, mode="atr", atr_mult=3.0):
    n = len(c)
    entry = o[d + 1]
    if np.isnan(entry) or entry <= 0:
        return None
    stop = entry * (1 - stop_pct); risk = entry - stop
    if risk <= 0:
        return None
    trail = stop; breakeven = False; exit_px = None; exit_idx = None
    for j in range(d + 1, min(d + 1 + max_hold, n)):
        if mode == "atr":
            if not breakeven and c[j] >= entry + risk:
                breakeven = True
            if breakeven and np.isfinite(atr[j]):
                trail = max(trail, c[j] - atr_mult * atr[j])
            stop_now = trail
        else:  # ma breakdown
            if not breakeven and c[j] >= entry + risk:
                breakeven = True
            stop_now = entry if breakeven else stop
            ma_line = ma20 if mode == "ma20" else ma10
            if breakeven and np.isfinite(ma_line[j]) and c[j] < ma_line[j]:
                exit_px = c[j]; exit_idx = j; break
        if l[j] <= stop_now:
            exit_px = stop_now; exit_idx = j; break
    if exit_px is None:
        exit_idx = min(d + max_hold, n - 1); exit_px = c[exit_idx]
    r = (exit_px - entry) / risk - (entry + exit_px) * cost_bps / 1e4 / risk
    return {"r": r, "exit_idx": exit_idx, "exit_px": exit_px, "entry": entry}


def aggregate(trs):
    rs = np.array([t["r"] for t in trs])
    wins = rs[rs > 0]; losses = rs[rs <= 0]
    pf = wins.sum() / abs(losses.sum()) if len(losses) and losses.sum() != 0 else float('inf')
    return f"n={len(rs)} win={np.mean(rs>0):.3f} meanR={np.mean(rs):.3f} medianR={np.median(rs):.3f} PF={pf:.2f}"


def main() -> int:
    o, h, l, c, v = load()
    setup = strict_setup(c, h, l, v)
    S = list(c.columns)
    buckets = {m: [] for m in (3, 4, 5, 6)}
    buckets["ma10"] = []; buckets["ma20"] = []
    for s in S:
        oo = o[s].values; hh = h[s].values; ll = l[s].values; cc = c[s].values
        aa = atr_series(h[s], l[s], c[s]).values
        ma10 = pd.Series(c[s]).rolling(10).mean().values
        ma20 = pd.Series(c[s]).rolling(20).mean().values
        ss = setup[s].values
        n = len(cc)
        for d in range(n - 1):
            if not ss[d]:
                continue
            for m in (3, 4, 5, 6):
                t = simulate_trade(oo, hh, ll, cc, aa, ma10, ma20, d, mode="atr", atr_mult=m)
                if t: buckets[m].append(t)
            t10 = simulate_trade(oo, hh, ll, cc, aa, ma10, ma20, d, mode="ma10")
            t20 = simulate_trade(oo, hh, ll, cc, aa, ma10, ma20, d, mode="ma20")
            if t10: buckets["ma10"].append(t10)
            if t20: buckets["ma20"].append(t20)
    for k, v in buckets.items():
        print(f"ATR_mult={k}" if isinstance(k, int) else f"{k}_exit", aggregate(v))


if __name__ == "__main__":
    raise SystemExit(main())
