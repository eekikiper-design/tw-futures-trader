#!/usr/bin/env python3
"""VCP 鬆緊掃描：逐項放寬條件，看交易數 vs Sharpe 的平衡點。"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, "scripts")
from vcp_trade_rr import atr_series, load


def setup(close, high, low, vol, bk_vol=1.5, dry_mult=0.8, r10_max=0.12, trend="strict"):
    ma50 = close.rolling(50).mean(); ma150 = close.rolling(150).mean(); ma200 = close.rolling(200).mean()
    if trend == "strict":
        t = (close > ma50) & (ma50 > ma150) & (ma150 > ma200) & (ma50 > ma50.shift(5)) & (ma200 > ma200.shift(20))
    else:
        t = close > ma200
    r10 = (high.rolling(10).max() - low.rolling(10).min()) / low.rolling(10).min()
    r20 = (high.rolling(20).max() - low.rolling(20).min()) / low.rolling(20).min()
    r60 = (high.rolling(60).max() - low.rolling(60).min()) / low.rolling(60).min()
    contraction = (r60 > r20) & (r20 > r10) & (r10 < r10_max)
    v10 = vol.rolling(10).mean(); v50 = vol.rolling(50).mean()
    dry = v10 < v50 * dry_mult
    pivot = high.rolling(10).max().shift(1)
    breakout = (close > pivot) & (vol > v50 * bk_vol)
    return t & contraction & dry & breakout


def run(sig, atr_mult=4.0, stop_pct=0.05, max_pos=10, rs_quantile=0.5, risk_pct=0.005):
    o, h, l, c, v = load()
    rs = c / c.shift(63) - 1
    S = list(c.columns)
    dates = list(o.index)
    data = {s: {"o": o[s].values, "h": h[s].values, "l": l[s].values, "c": c[s].values,
                "atr": atr_series(h[s], l[s], c[s]).values, "setup": sig[s].values, "rs": rs[s].values} for s in S}
    n_days = len(dates); date_pos = {d: i for i, d in enumerate(dates)}
    cash = 1_000_000.0; capital = cash; open_pos = {}; eq = []
    for d in range(1, n_days):
        day = dates[d]
        for s in list(open_pos.keys()):
            p = open_pos[s]; i = date_pos[day]
            hi, lo, cl, at = data[s]["h"][i], data[s]["l"][i], data[s]["c"][i], data[s]["atr"][i]
            if not p["be"] and cl >= p["entry"] + p["rps"]: p["be"] = True
            if p["be"] and np.isfinite(at): p["trail"] = max(p["trail"], cl - atr_mult * at)
            stop = p["trail"]; exit_px = None
            if lo <= stop: exit_px = stop
            elif (d - p["ei"]) >= 60: exit_px = cl
            if exit_px is not None and np.isfinite(exit_px):
                cash += (exit_px - p["entry"]) * p["shares"] - (p["entry"] + exit_px) * p["shares"] * 10 / 1e4
                del open_pos[s]
        if len(open_pos) < max_pos:
            prev = d - 1
            cand = [s for s in S if data[s]["setup"][prev]]
            if cand:
                rv = {s: data[s]["rs"][prev] for s in cand if np.isfinite(data[s]["rs"][prev])}
                if rv:
                    thr = np.quantile(list(rv.values()), rs_quantile)
                    cand = sorted([s for s, r in rv.items() if r >= thr], key=lambda s: -rv[s])
                    for s in cand:
                        if len(open_pos) >= max_pos: break
                        entry = data[s]["o"][d]
                        if not np.isfinite(entry) or entry <= 0: continue
                        stop = entry * (1 - stop_pct); risk = entry - stop
                        if not np.isfinite(risk) or risk <= 0: continue
                        shares = int((cash * risk_pct) // risk)
                        if shares <= 0: continue
                        open_pos[s] = {"entry": entry, "shares": shares, "rps": risk, "trail": stop, "be": False, "ei": d}
        eq.append(cash / capital)
    return pd.Series(eq, index=dates[1:])


def perf(eq):
    ret = eq.pct_change().fillna(0.0)
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    cagr = eq.iloc[-1] ** (1 / years) - 1 if eq.iloc[-1] > 0 else 0.0
    sharpe = ret.mean() / ret.std(ddof=1) * np.sqrt(252) if ret.std(ddof=1) > 0 else 0.0
    mdd = (eq / eq.cummax() - 1).min()
    return cagr, sharpe, mdd


def main() -> int:
    o, h, l, c, v = load()
    variants = [
        ("基準(bk1.5/dry0.8/r10.12/嚴格)", dict()),
        ("放寬突破量 bk=1.2", dict(bk_vol=1.2)),
        ("放寬突破量 bk=1.0", dict(bk_vol=1.0)),
        ("放寬突破量 bk=0.8", dict(bk_vol=0.8)),
        ("放寬量縮 dry=0.9", dict(dry_mult=0.9)),
        ("放寬量縮 dry=1.0", dict(dry_mult=1.0)),
        ("放寬收縮 r10=0.15", dict(r10_max=0.15)),
        ("放寬收縮 r10=0.20", dict(r10_max=0.20)),
        ("放寬趨勢 僅close>MA200", dict(trend="loose")),
        ("bk=1.0+dry=1.0", dict(bk_vol=1.0, dry_mult=1.0)),
    ]
    print(f"{'變體':<28}{'訊號/年':>8}{'CAGR':>9}{'Sharpe':>8}{'MDD':>9}")
    for label, kw in variants:
        sig = setup(c, h, l, v, **kw)
        n_sig = int(sig.sum().sum())
        eq = run(sig)
        cagr, sharpe, mdd = perf(eq)
        print(f"{label:<28}{n_sig/11:>8.0f}{cagr:>+9.2%}{sharpe:>8.2f}{mdd:>9.2%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
