#!/usr/bin/env python3
"""H1：Stage2 + RS 選股，對應個股期貨（修正後，無 lookahead）。"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, "scripts")
from tw_futures.research.trend import performance

STOCK_DIR = Path("data/asof/prices_2015_2026")
FUT_DIR = Path("data/taifex/continuous")


def load_stock_close() -> pd.DataFrame:
    frames = {}
    for p in STOCK_DIR.glob("*.csv"):
        df = pd.read_csv(p, usecols=["date", "close"], parse_dates=["date"]).dropna()
        if not df.empty:
            frames[p.stem] = df.set_index("date")["close"]
    return pd.DataFrame(frames).sort_index()


def main() -> int:
    stock = load_stock_close()
    # futures adj_close + volume
    adj, volm = {}, {}
    for p in FUT_DIR.glob("*.csv"):
        df = pd.read_csv(p, usecols=["date", "adj_close", "volume"], parse_dates=["date"]).dropna(subset=["adj_close"])
        if not df.empty:
            s = p.stem
            adj[s] = df.set_index("date")["adj_close"]
            volm[s] = df.set_index("date")["volume"].mean()
    fut = pd.DataFrame(adj).sort_index()
    common = [s for s in stock.columns if s in fut.columns]
    # liquidity filter: futures 日均量 >= 50
    S = [s for s in common if volm.get(s, 0) >= 50]
    print("symbols after liquidity filter:", len(S))
    stock = stock[S].sort_index(); fut = fut[S].sort_index()
    idx = fut.index
    ret = fut.pct_change().fillna(0.0)
    ma150 = stock.rolling(150).mean(); ma200 = stock.rolling(200).mean()
    stage2 = (stock > ma150) & (stock > ma200) & (ma200 > ma200.shift(1))
    rs = stock / stock.shift(63) - 1
    # align signals to futures dates
    stage2_arr = stage2.reindex(idx).fillna(False).values
    rs_arr = rs.reindex(idx).values
    ret_arr = ret.values
    arr = np.zeros(ret_arr.shape)
    N = 20
    months = idx.to_period("M")
    daymap = pd.Series(np.arange(len(idx)), index=idx)
    for m, day_pos in daymap.groupby(months):
        prev_end = (m.to_timestamp("M") - pd.offsets.MonthEnd(1))
        sig_dates = idx[idx <= prev_end]
        if len(sig_dates) == 0:
            continue
        sig_row = int(daymap.loc[sig_dates[-1]])
        s2 = stage2_arr[sig_row]; r = rs_arr[sig_row]
        elig = [i for i in range(len(S)) if bool(s2[i]) and np.isfinite(r[i])]
        if not elig:
            continue
        sel = sorted(elig, key=lambda i: -r[i])[:N]
        for d in day_pos.values:
            arr[d, sel] = 1.0 / len(sel)
    port = (arr * ret_arr).sum(axis=1)
    turnover = np.abs(np.diff(np.concatenate([[np.zeros(len(S))], arr]), axis=0)).sum(axis=1)
    port_net = port - turnover * 2 / 10000
    taiex_c = pd.read_csv("data/finmind/market/TAIEX.csv", parse_dates=["date"]).set_index("date")["close"].reindex(idx).ffill()
    taiex = taiex_c.pct_change().fillna(0.0)
    # H1.1 regime filter: TAIEX > 200MA 才持有（shift 1 無前視）
    regime = (taiex_c > taiex_c.rolling(200).mean()).shift(1).fillna(False).reindex(idx).values
    arr_r = arr * regime[:, None]
    port_r = (arr_r * ret_arr).sum(axis=1)
    turn_r = np.abs(np.diff(np.concatenate([[np.zeros(len(S))], arr_r]), axis=0)).sum(axis=1)
    port_r_net = port_r - turn_r * 2 / 10000
    for name, r in [("H1", pd.Series(port_net, index=idx)), ("H1_regime", pd.Series(port_r_net, index=idx)), ("TAIEX", taiex)]:
        out = {}
        for label, sl in [("full", slice(None, None)), ("is", slice(None, "2021-12-31")), ("oos", slice("2022-01-01", None))]:
            rr = r.loc[sl].dropna(); out.update({f"{label}_{k}": round(v, 4) for k, v in performance(rr).items()})
        print(name, out)
    out = Path("reports/agent_research/2026-11-18_H1"); out.mkdir(parents=True, exist_ok=True)
    pd.Series(port_net, index=idx).to_csv(out / "returns.csv", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
