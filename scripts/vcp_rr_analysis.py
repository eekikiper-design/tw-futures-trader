#!/usr/bin/env python3
"""VCP trade-level：IS/OOS 切分 + 年化報酬模擬。"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, "scripts")
from vcp_trade_rr import atr_series, load, strict_setup


def simulate(stop_pct=0.05, cost_bps=10, max_hold=60):
    o, h, l, c, v = load()
    setup = strict_setup(c, h, l, v)
    S = list(c.columns)
    dates = list(o.index)
    trades = []
    for s in S:
        oo = o[s].values; hh = h[s].values; ll = l[s].values; cc = c[s].values; aa = atr_series(h[s], l[s], c[s]).values; ss = setup[s].values
        n = len(cc)
        for d in range(n - 1):
            if not ss[d] or np.isnan(oo[d + 1]):
                continue
            entry = oo[d + 1]; stop = entry * (1 - stop_pct); risk = entry - stop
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
            r = (exit_px - entry) / risk - (entry + exit_px) * cost_bps / 1e4 / risk
            trades.append((dates[d + 1], r))
    return trades


def stats(rs):
    rs = np.array(rs)
    wins = rs[rs > 0]; losses = rs[rs <= 0]
    pf = wins.sum() / abs(losses.sum()) if len(losses) and losses.sum() != 0 else float('inf')
    return {"n": len(rs), "win_rate": float(np.mean(rs > 0)), "mean_R": float(np.mean(rs)), "median_R": float(np.median(rs)), "pf": float(pf)}


def main() -> int:
    trades = simulate(0.05, 10, 60)
    trades.sort()
    dates = [t[0] for t in trades]; r = np.array([t[1] for t in trades])
    is_mask = np.array([d <= pd.Timestamp('2021-12-31') for d in dates])
    oos_mask = ~is_mask
    print("IS ", stats(r[is_mask]))
    print("OOS", stats(r[oos_mask]))
    # 年化：單筆接續、每筆風險 0.3%
    risk_pct = 0.003
    eq = 1.0; eq_curve = []
    for x in r:
        eq *= (1 + x * risk_pct)
        eq_curve.append(eq)
    eq = pd.Series(eq_curve, index=dates)
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    cagr = eq.iloc[-1] ** (1 / years) - 1 if years > 0 else 0
    dd = (eq / eq.cummax() - 1).min()
    print(f"sequential 0.3% risk: CAGR={cagr:.2%} MDD={dd:.2%} final={eq.iloc[-1]:.2f}x")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
