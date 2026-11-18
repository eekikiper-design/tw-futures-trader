#!/usr/bin/env python3
"""VCP 多檔並行資金模擬：RS 選股 + 停損 + 保本 + ATR 移動止盈（可選 3R 目標）。"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, "scripts")
from vcp_trade_rr import atr_series, load, strict_setup


def run(risk_pct=0.005, stop_pct=0.05, atr_mult=3.0, take_3r=False, max_pos=10, rs_quantile=0.5, cost_bps=10) -> pd.Series:
    o, h, l, c, v = load()
    setup = strict_setup(c, h, l, v)
    rs = c / c.shift(63) - 1
    S = list(c.columns)
    dates = list(o.index)
    # per-symbol arrays
    data = {}
    for s in S:
        data[s] = {
            "o": o[s].values, "h": h[s].values, "l": l[s].values, "c": c[s].values,
            "atr": atr_series(h[s], l[s], c[s]).values, "setup": setup[s].values, "rs": rs[s].values,
        }
    n_days = len(dates)
    date_pos = {d: i for i, d in enumerate(dates)}
    capital = 1_000_000.0
    cash = capital
    open_pos = {}  # symbol -> dict
    eq_curve = []
    for d in range(1, n_days):
        day = dates[d]
        # 1) exits using today's bars
        for s in list(open_pos.keys()):
            p = open_pos[s]; i = date_pos[day]
            if i >= n_days:
                continue
            hi = data[s]["h"][i]; lo = data[s]["l"][i]; cl = data[s]["c"][i]; at = data[s]["atr"][i]
            # breakeven / trailing (update before stop check using close)
            if not p["breakeven"] and cl >= p["entry"] + p["risk_per_share"]:
                p["breakeven"] = True
            if p["breakeven"] and np.isfinite(at):
                p["trail"] = max(p["trail"], cl - atr_mult * at)
            stop = p["trail"]
            exit_px = None
            if lo <= stop:
                exit_px = stop
            elif take_3r and hi >= p["entry"] + 3 * p["risk_per_share"]:
                exit_px = p["entry"] + 3 * p["risk_per_share"]
            elif (d - p["entry_idx"]) >= 60:
                exit_px = cl
            if exit_px is not None:
                pnl = (exit_px - p["entry"]) * p["shares"]
                cost = (p["entry"] + exit_px) * p["shares"] * cost_bps / 1e4
                cash += pnl - cost
                del open_pos[s]
        # 2) new entries from setups at d-1
        if len(open_pos) < max_pos:
            prev = d - 1
            cand = [s for s in S if data[s]["setup"][prev]]
            if cand:
                rs_vals = {s: data[s]["rs"][prev] for s in cand if np.isfinite(data[s]["rs"][prev])}
                if rs_vals:
                    thr = np.quantile(list(rs_vals.values()), rs_quantile)
                    cand = [s for s, r in rs_vals.items() if r >= thr]
                    # 依 RS 排序，優先開最強
                    cand = sorted(cand, key=lambda s: -rs_vals[s])
                    for s in cand:
                        if len(open_pos) >= max_pos:
                            break
                        entry = data[s]["o"][d]
                        if np.isnan(entry) or entry <= 0:
                            continue
                        stop = entry * (1 - stop_pct)
                        risk = entry - stop
                        if risk <= 0:
                            continue
                        shares = int((cash * risk_pct) // risk)
                        if shares <= 0:
                            continue
                        open_pos[s] = {"entry": entry, "shares": shares, "risk_per_share": risk, "trail": stop, "breakeven": False, "entry_idx": d}
        equity = cash
        eq_curve.append(equity / capital)
    return pd.Series(eq_curve, index=dates[1:])


def perf(eq):
    ret = eq.pct_change().fillna(0.0)
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    cagr = eq.iloc[-1] ** (1 / years) - 1 if years > 0 and eq.iloc[-1] > 0 else 0.0
    sharpe = float(ret.mean() / ret.std(ddof=1) * np.sqrt(252)) if ret.std(ddof=1) > 0 else 0.0
    dd = (eq / eq.cummax() - 1).min()
    return {"cagr": round(cagr, 4), "sharpe": round(sharpe, 3), "mdd": round(float(dd), 4), "final": round(float(eq.iloc[-1]), 2)}


def main() -> int:
    for atr_mult in (2.0, 3.0, 4.0):
        for take in (False, True):
            eq = run(atr_mult=atr_mult, take_3r=take)
            print(f"ATR_mult={atr_mult} take_3R={take}: {perf(eq)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
