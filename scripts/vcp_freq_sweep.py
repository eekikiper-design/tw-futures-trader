#!/usr/bin/env python3
"""VCP 頻率 vs 品質掃描：一次只變一個參數，回報交易數/年、CAGR、Sharpe、MDD。"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, "scripts")
from vcp_trade_rr import atr_series, load


def make_setup(close, high, low, vol, vol_mult=1.5, contraction_thr=0.12):
    ma50 = close.rolling(50).mean(); ma150 = close.rolling(150).mean(); ma200 = close.rolling(200).mean()
    trend = (close > ma50) & (ma50 > ma150) & (ma150 > ma200) & (ma50 > ma50.shift(5)) & (ma200 > ma200.shift(20))
    r10 = (high.rolling(10).max() - low.rolling(10).min()) / low.rolling(10).min()
    r20 = (high.rolling(20).max() - low.rolling(20).min()) / low.rolling(20).min()
    r60 = (high.rolling(60).max() - low.rolling(60).min()) / low.rolling(60).min()
    contraction = (r60 > r20) & (r20 > r10) & (r10 < contraction_thr)
    v10 = vol.rolling(10).mean(); v50 = vol.rolling(50).mean()
    dry = v10 < v50 * 0.8
    pivot = high.rolling(10).max().shift(1)
    breakout = (close > pivot) & (vol > v50 * vol_mult)
    return trend & contraction & dry & breakout


def simulate(setup, rs, rs_quantile, max_pos, risk_pct=0.005, stop_pct=0.05, atr_mult=4.0, cost_bps=10):
    o, h, l, c, v = load()
    S = list(c.columns)
    dates = list(o.index)
    data = {}
    for s in S:
        data[s] = {
            "o": o[s].values, "h": h[s].values, "l": l[s].values, "c": c[s].values,
            "atr": atr_series(h[s], l[s], c[s]).values, "setup": setup[s].values, "rs": rs[s].values,
        }
    capital = 1_000_000.0; cash = capital; open_pos = {}
    entries = 0; eq = []
    for d in range(1, len(dates)):
        for s in list(open_pos):
            p = open_pos[s]
            cl = data[s]["c"][d]; lo = data[s]["l"][d]; at = data[s]["atr"][d]
            if not p["be"] and cl >= p["entry"] + p["risk"]:
                p["be"] = True
            if p["be"] and np.isfinite(at):
                p["trail"] = max(p["trail"], cl - atr_mult * at)
            exit_px = None
            if lo <= p["trail"]:
                exit_px = p["trail"]
            elif (d - p["eidx"]) >= 60:
                exit_px = cl
            if exit_px is not None:
                pnl = (exit_px - p["entry"]) * p["shares"]
                cash += pnl - (p["entry"] + exit_px) * p["shares"] * cost_bps / 1e4
                del open_pos[s]
        if len(open_pos) < max_pos:
            cand = [s for s in S if data[s]["setup"][d - 1]]
            if cand:
                rv = {s: data[s]["rs"][d - 1] for s in cand if np.isfinite(data[s]["rs"][d - 1])}
                if rv:
                    thr = np.quantile(list(rv.values()), rs_quantile) if rs_quantile < 1.0 else -np.inf
                    cand = [s for s, r in rv.items() if r >= thr]
                    cand = sorted(cand, key=lambda s: -rv[s])
                    for s in cand:
                        if len(open_pos) >= max_pos:
                            break
                        entry = data[s]["o"][d]
                        if not np.isfinite(entry) or entry <= 0:
                            continue
                        stop = entry * (1 - stop_pct); risk = entry - stop
                        if not np.isfinite(risk) or risk <= 0:
                            continue
                        if not np.isfinite(cash):
                            continue
                        shares = int((cash * risk_pct) // risk)
                        if shares <= 0:
                            continue
                        open_pos[s] = {"entry": entry, "shares": shares, "risk": risk, "trail": stop, "be": False, "eidx": d}
                        entries += 1
        eq.append(cash / capital)
    eq = pd.Series(eq, index=dates[1:])
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    cagr = eq.iloc[-1] ** (1 / years) - 1 if years > 0 and eq.iloc[-1] > 0 else 0.0
    ret = eq.pct_change().fillna(0.0)
    sharpe = float(ret.mean() / ret.std(ddof=1) * np.sqrt(252)) if ret.std(ddof=1) > 0 else 0.0
    dd = float((eq / eq.cummax() - 1).min())
    return entries, cagr, sharpe, dd


def main() -> int:
    o, h, l, c, v = load()
    rs = c / c.shift(63) - 1
    base = dict(vol_mult=1.5, contraction_thr=0.12, rs_quantile=0.5, max_pos=10)
    sweeps = {
        "vol_mult": [1.5, 1.2, 1.0],
        "contraction_thr": [0.12, 0.15, 0.20],
        "rs_quantile": [0.5, 0.7, 1.0],
        "max_pos": [10, 20],
    }
    for key, vals in sweeps.items():
        print(f"--- {key} ---")
        for val in vals:
            cfg = dict(base); cfg[key] = val
            setup = make_setup(c, h, l, v, vol_mult=cfg["vol_mult"], contraction_thr=cfg["contraction_thr"])
            n, cagr, sharpe, dd = simulate(setup, rs, cfg["rs_quantile"], cfg["max_pos"])
            print(f"  {key}={val}: trades/yr={n/10.8:.0f} CAGR={cagr:.2%} Sharpe={sharpe:.2f} MDD={dd:.1%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
