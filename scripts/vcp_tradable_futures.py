#!/usr/bin/env python3
"""VCP 嚴格版訊號（股票）→ 執行對應個股期貨（低交易成本）。"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, "scripts")
from tw_futures.research.trend import performance

STOCK_DIR = Path("data/asof/prices_2015_2026")
FUT_DIR = Path("data/taifex/continuous")


def load_stock():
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
    close, high, low, vol = load_stock()
    fut_adj, fvol = {}, {}
    for p in FUT_DIR.glob("*.csv"):
        df = pd.read_csv(p, usecols=["date", "adj_close", "volume"], parse_dates=["date"]).dropna(subset=["adj_close"])
        if not df.empty:
            s = p.stem; fut_adj[s] = df.set_index("date")["adj_close"]; fvol[s] = df.set_index("date")["volume"].mean()
    fut = pd.DataFrame(fut_adj).sort_index()
    S = [s for s in close.columns if s in fut.columns and fvol.get(s, 0) >= 50]
    print("symbols after liquidity filter:", len(S))
    close = close[S]; high = high[S]; low = low[S]; vol = vol[S]; fut = fut[S].sort_index()
    setup = strict_setup(close, high, low, vol)
    recent = setup.rolling(20).max().shift(1).fillna(False)
    rs = close / close.shift(63) - 1
    idx = fut.index
    ret = fut.pct_change().fillna(0.0)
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
    taiex_c = pd.read_csv("data/finmind/market/TAIEX.csv", parse_dates=["date"]).set_index("date")["close"].reindex(idx).ffill()
    regime = (taiex_c > taiex_c.rolling(200).mean()).shift(1).fillna(False).reindex(idx).values
    arr = arr * regime[:, None]
    port = (arr * ret_arr).sum(axis=1)
    turnover = np.abs(np.diff(np.concatenate([[np.zeros(len(S))], arr]), axis=0)).sum(axis=1)
    taiex_ret = taiex_c.pct_change().fillna(0.0)
    for cost in (2, 10, 20):
        net = port - turnover * cost / 10000
        r = pd.Series(net, index=idx)
        out = {}
        for label, sl in [("full", slice(None, None)), ("oos", slice("2022-01-01", None))]:
            rr = r.loc[sl].dropna(); out.update({f"{label}_{k}": round(v, 4) for k, v in performance(rr).items()})
        print(f"VCP_futures cost={cost}bps", out)
    out = {}
    for label, sl in [("full", slice(None, None)), ("oos", slice("2022-01-01", None))]:
        rr = taiex_ret.loc[sl].dropna(); out.update({f"{label}_{k}": round(v, 4) for k, v in performance(rr).items()})
    print("TAIEX", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
