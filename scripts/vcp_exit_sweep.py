#!/usr/bin/env python3
"""VCP bk=1.2 賣出方式掃描：ATR移動 / MA跌破 / 固定目標 / 時間出場。"""

from __future__ import annotations

import sys

import numpy as np
import pandas as pd

sys.path.insert(0, "scripts")
from vcp_trade_rr import atr_series, load
from vcp_bk12_report import setup_bk12


def run(exit_mode, exit_param, atr_mult=4.0, stop_pct=0.05, max_pos=10, rs_quantile=0.5, risk_pct=0.005, cost_bps=10):
    o, h, l, c, v = load()
    sig = setup_bk12(c, h, l, v)
    rs = c / c.shift(63) - 1
    S = list(c.columns); dates = list(o.index)
    ma10 = {s: c[s].rolling(10).mean().values for s in S}
    ma20 = {s: c[s].rolling(20).mean().values for s in S}
    data = {s: {"o": o[s].values, "h": h[s].values, "l": l[s].values, "c": c[s].values,
                "atr": atr_series(h[s], l[s], c[s]).values, "setup": sig[s].values, "rs": rs[s].values} for s in S}
    n_days = len(dates); date_pos = {d: i for i, d in enumerate(dates)}
    cash = 1_000_000.0; capital = cash; open_pos = {}; eq = []; trades = []
    for d in range(1, n_days):
        day = dates[d]
        for s in list(open_pos.keys()):
            p = open_pos[s]; i = date_pos[day]
            hi, lo, cl, at = data[s]["h"][i], data[s]["l"][i], data[s]["c"][i], data[s]["atr"][i]
            if not p["be"] and cl >= p["entry"] + p["rps"]: p["be"] = True
            stop = p["trail"]; exit_px = None
            if exit_mode == "atr":
                if p["be"] and np.isfinite(at): p["trail"] = max(p["trail"], cl - atr_mult * at)
                stop = p["trail"]
                if lo <= stop: exit_px = stop
            elif exit_mode == "ma":
                ma_line = ma10[s][i] if exit_param == 10 else ma20[s][i]
                if p["be"] and np.isfinite(ma_line) and cl < ma_line: exit_px = cl
                elif lo <= stop: exit_px = stop
            elif exit_mode == "target":
                if p["be"] and hi >= p["entry"] + exit_param * p["rps"]: exit_px = p["entry"] + exit_param * p["rps"]
                elif lo <= stop: exit_px = stop
            elif exit_mode == "time":
                if (d - p["ei"]) >= exit_param: exit_px = cl
                elif lo <= stop: exit_px = stop
            if (d - p["ei"]) >= 60 and exit_px is None: exit_px = cl
            if exit_px is not None and np.isfinite(exit_px):
                pnl = (exit_px - p["entry"]) * p["shares"] - (p["entry"] + exit_px) * p["shares"] * cost_bps / 1e4
                cash += pnl
                trades.append(pnl / (p["rps"] * p["shares"]) if p["rps"] > 0 else 0)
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
    return pd.Series(eq, index=dates[1:]), np.array(trades)


def perf(eq):
    ret = eq.pct_change().fillna(0.0)
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    cagr = eq.iloc[-1] ** (1 / years) - 1
    sharpe = ret.mean() / ret.std(ddof=1) * np.sqrt(252)
    mdd = (eq / eq.cummax() - 1).min()
    return cagr, sharpe, mdd


def main() -> int:
    variants = [
        ("ATR3", "atr", None, 3.0),
        ("ATR4(基準)", "atr", None, 4.0),
        ("ATR5", "atr", None, 5.0),
        ("ATR6", "atr", None, 6.0),
        ("MA10跌破", "ma", 10, None),
        ("MA20跌破", "ma", 20, None),
        ("固定+2R", "target", 2, None),
        ("固定+3R", "target", 3, None),
        ("時間20日", "time", 20, None),
        ("時間40日", "time", 40, None),
    ]
    print(f"{'賣出方式':<14}{'交易數':>7}{'CAGR':>9}{'Sharpe':>8}{'MDD':>9}{'勝率':>8}{'平均R':>8}")
    for label, mode, param, atm in variants:
        eq, tr = run(mode, param, atr_mult=atm if atm else 4.0)
        cagr, sharpe, mdd = perf(eq)
        print(f"{label:<14}{len(tr):>7}{cagr:>+9.2%}{sharpe:>8.2f}{mdd:>9.2%}{np.mean(tr>0):>8.0%}{np.mean(tr):>+8.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
