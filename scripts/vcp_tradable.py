#!/usr/bin/env python3
"""VCP 嚴格版 → 可交易回測（現股、每月 rebalance、無前視）。"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, "scripts")
from tw_futures.research.trend import performance

STOCK_DIR = Path("data/asof/prices_2015_2026")


def load():
    close, high, low, vol = {}, {}, {}, {}
    for p in STOCK_DIR.glob("*.csv"):
        df = pd.read_csv(p, usecols=["date", "open", "high", "low", "close", "volume"], parse_dates=["date"]).dropna(subset=["close", "high", "low"])
        if df.empty:
            continue
        s = p.stem; x = df.set_index("date")
        close[s] = x["close"]; high[s] = x["high"]; low[s] = x["low"]; vol[s] = x["volume"]
    return pd.DataFrame(close).sort_index(), pd.DataFrame(high).sort_index(), pd.DataFrame(low).sort_index(), pd.DataFrame(vol).sort_index()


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


def main() -> int:
    close, high, low, vol = load()
    setup = strict_setup(close, high, low, vol)
    recent = setup.rolling(20).max().shift(1).fillna(False)  # 近 20 日內有 setup（用 t-1 前資訊）
    rs = close / close.shift(63) - 1
    ret = close.pct_change().fillna(0.0)
    idx = close.index
    S = list(close.columns)
    setup_arr = recent.reindex(idx).fillna(False).values
    rs_arr = rs.reindex(idx).values
    ret_arr = ret.values
    arr = np.zeros(ret_arr.shape)
    N = 10
    months = idx.to_period("M"); daymap = pd.Series(np.arange(len(idx)), index=idx)
    for m, day_pos in daymap.groupby(months):
        prev_end = m.to_timestamp("M") - pd.offsets.MonthEnd(1)
        sig_dates = idx[idx <= prev_end]
        if len(sig_dates) == 0:
            continue
        sig_row = int(daymap.loc[sig_dates[-1]])
        v = setup_arr[sig_row]; r = rs_arr[sig_row]
        elig = [i for i in range(len(S)) if bool(v[i]) and np.isfinite(r[i])]
        if not elig:
            continue
        sel = sorted(elig, key=lambda i: -r[i])[:N]
        for d in day_pos.values:
            arr[d, sel] = 1.0 / len(sel)
    # regime filter TAIEX > 200MA
    taiex_c = pd.read_csv("data/finmind/market/TAIEX.csv", parse_dates=["date"]).set_index("date")["close"].reindex(idx).ffill()
    regime = (taiex_c > taiex_c.rolling(200).mean()).shift(1).fillna(False).reindex(idx).values
    arr = arr * regime[:, None]
    port = (arr * ret_arr).sum(axis=1)
    turnover = np.abs(np.diff(np.concatenate([[np.zeros(len(S))], arr]), axis=0)).sum(axis=1)
    taiex_ret = taiex_c.pct_change().fillna(0.0)
    for cost in (2, 20, 50):
        port_net = port - turnover * cost / 10000
        r = pd.Series(port_net, index=idx)
        out = {}
        for label, sl in [("full", slice(None, None)), ("oos", slice("2022-01-01", None))]:
            rr = r.loc[sl].dropna(); out.update({f"{label}_{k}": round(v, 4) for k, v in performance(rr).items()})
        print(f"VCP_tradable cost={cost}bps", out)
    for name, r in [("TAIEX", taiex_ret)]:
        out = {}
        for label, sl in [("full", slice(None, None)), ("is", slice(None, "2021-12-31")), ("oos", slice("2022-01-01", None))]:
            rr = r.loc[sl].dropna(); out.update({f"{label}_{k}": round(v, 4) for k, v in performance(rr).items()})
        print(name, out)
    out = Path("reports/agent_research/2026-11-18_VCP_tradable"); out.mkdir(parents=True, exist_ok=True)
    pd.Series(port_net, index=idx).to_csv(out / "returns.csv", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
