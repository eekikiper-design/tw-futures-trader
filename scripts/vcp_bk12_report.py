#!/usr/bin/env python3
"""VCP bk=1.2 完整回測報告：逐筆交易 + 逐年 + 逐月。"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, "scripts")
from vcp_trade_rr import atr_series, load, strict_setup


def setup_bk12(close, high, low, vol):
    # 只改 bk 1.5 -> 1.2，其餘同 strict_setup
    ma50 = close.rolling(50).mean(); ma150 = close.rolling(150).mean(); ma200 = close.rolling(200).mean()
    trend = (close > ma50) & (ma50 > ma150) & (ma150 > ma200) & (ma50 > ma50.shift(5)) & (ma200 > ma200.shift(20))
    r10 = (high.rolling(10).max() - low.rolling(10).min()) / low.rolling(10).min()
    r20 = (high.rolling(20).max() - low.rolling(20).min()) / low.rolling(20).min()
    r60 = (high.rolling(60).max() - low.rolling(60).min()) / low.rolling(60).min()
    contraction = (r60 > r20) & (r20 > r10) & (r10 < 0.12)
    v10 = vol.rolling(10).mean(); v50 = vol.rolling(50).mean()
    dry = v10 < v50 * 0.8
    pivot = high.rolling(10).max().shift(1)
    breakout = (close > pivot) & (vol > v50 * 1.2)
    return trend & contraction & dry & breakout


def run_full(atr_mult=4.0, stop_pct=0.05, max_pos=10, rs_quantile=0.5, risk_pct=0.005, cost_bps=10):
    o, h, l, c, v = load()
    sig = setup_bk12(c, h, l, v)
    rs = c / c.shift(63) - 1
    S = list(c.columns); dates = list(o.index)
    data = {s: {"o": o[s].values, "h": h[s].values, "l": l[s].values, "c": c[s].values,
                "atr": atr_series(h[s], l[s], c[s]).values, "setup": sig[s].values, "rs": rs[s].values} for s in S}
    n_days = len(dates); date_pos = {d: i for i, d in enumerate(dates)}
    cash = 1_000_000.0; capital = cash; open_pos = {}; eq = []
    trades = []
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
                pnl = (exit_px - p["entry"]) * p["shares"]
                cost = (p["entry"] + exit_px) * p["shares"] * cost_bps / 1e4
                cash += pnl - cost
                r = (exit_px - p["entry"]) / p["rps"] - cost / (p["rps"] * p["shares"]) if p["rps"] > 0 else 0
                trades.append({"symbol": s, "entry": p["entry_date"], "exit": day, "r": r, "pnl": pnl - cost})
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
                        open_pos[s] = {"entry": entry, "shares": shares, "rps": risk, "trail": stop, "be": False, "ei": d, "entry_date": day}
        eq.append(cash / capital)
    return pd.Series(eq, index=dates[1:]), pd.DataFrame(trades)


def perf(eq):
    ret = eq.pct_change().fillna(0.0)
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    cagr = eq.iloc[-1] ** (1 / years) - 1
    sharpe = ret.mean() / ret.std(ddof=1) * np.sqrt(252)
    mdd = (eq / eq.cummax() - 1).min()
    return cagr, sharpe, mdd


def main() -> int:
    eq, tr = run_full()
    cagr, sharpe, mdd = perf(eq)
    # 逐年
    yearly = eq.resample("1Y").last()
    yearly_ret = yearly.pct_change().dropna()
    # 逐月
    monthly = eq.resample("1M").last()
    monthly_ret = monthly.pct_change().dropna()
    print("=== VCP bk=1.2 完整回測報告 ===")
    print(f"全期：CAGR {cagr:.2%} Sharpe {sharpe:.2f} MDD {mdd:.2%} 期末 {eq.iloc[-1]:.2f}x")
    print(f"交易筆數：{len(tr)}（{len(tr)/11:.0f} 筆/年）")
    if len(tr):
        r = tr.r.values
        print(f"逐筆：勝率 {np.mean(r>0):.1%} 平均R {r.mean():+.2f} PF {r[r>0].sum()/abs(r[r<0].sum()) if (r<0).any() else float('inf'):.2f}")
    print(f"\n逐年報酬：")
    for y, ret in yearly_ret.items():
        print(f"  {y.year}: {ret:+.2%}")
    print(f"\n逐月統計：{len(monthly_ret)} 個月，勝率(正報酬月) {np.mean(monthly_ret>0):.1%}，平均月報酬 {monthly_ret.mean():+.2%}")
    print(f"  最佳月 {monthly_ret.idxmax().strftime('%Y-%m')} {monthly_ret.max():+.2%}，最差月 {monthly_ret.idxmin().strftime('%Y-%m')} {monthly_ret.min():+.2%}")
    # 儲存
    eq.to_csv("reports/vcp_bk12_equity.csv")
    tr.to_csv("reports/vcp_bk12_trades.csv", index=False)
    monthly_ret.to_csv("reports/vcp_bk12_monthly.csv")
    print("\n已儲存 reports/vcp_bk12_{equity,trades,monthly}.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
