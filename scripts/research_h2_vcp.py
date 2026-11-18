#!/usr/bin/env python3
"""H2a：H1.1 + VCP 收縮 + 量能萎縮（Gemini 邏輯，修正後無 lookahead）。"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, "scripts")
from tw_futures.research.trend import performance

STOCK_DIR = Path("data/asof/prices_2015_2026")
FUT_DIR = Path("data/taifex/continuous")


def load_stock() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    close, high, low, vol = {}, {}, {}, {}
    for p in STOCK_DIR.glob("*.csv"):
        df = pd.read_csv(p, usecols=["date", "open", "high", "low", "close", "volume"], parse_dates=["date"]).dropna(subset=["close", "high", "low"])
        if df.empty:
            continue
        s = p.stem; x = df.set_index("date")
        close[s] = x["close"]; high[s] = x["high"]; low[s] = x["low"]; vol[s] = x["volume"]
    return pd.DataFrame(close).sort_index(), pd.DataFrame(high).sort_index(), pd.DataFrame(low).sort_index(), pd.DataFrame(vol).sort_index()


def main() -> int:
    close, high, low, vol = load_stock()
    adj, fvol = {}, {}
    for p in FUT_DIR.glob("*.csv"):
        df = pd.read_csv(p, usecols=["date", "adj_close", "volume"], parse_dates=["date"]).dropna(subset=["adj_close"])
        if not df.empty:
            s = p.stem; adj[s] = df.set_index("date")["adj_close"]; fvol[s] = df.set_index("date")["volume"].mean()
    fut = pd.DataFrame(adj).sort_index()
    common = [s for s in close.columns if s in fut.columns]
    S = [s for s in common if fvol.get(s, 0) >= 50]
    print("symbols after liquidity filter:", len(S))
    close = close[S]; high = high[S]; low = low[S]; vol = vol[S]; fut = fut[S].sort_index()
    idx = fut.index
    ret = fut.pct_change().fillna(0.0)
    # VCP conditions (on stock data)
    ma50 = close.rolling(50).mean(); ma150 = close.rolling(150).mean(); ma200 = close.rolling(200).mean()
    low52 = low.rolling(252).min(); high52 = high.rolling(252).max()
    cond_trend = (close > ma150) & (close > ma200) & (ma150 > ma200) & (ma200 > ma200.shift(20)) & (ma50 > ma150) & (close >= low52 * 1.25) & (close >= high52 * 0.75)
    r60 = (high.rolling(60).max() - low.rolling(60).min()) / low.rolling(60).min()
    r20 = (high.rolling(20).max() - low.rolling(20).min()) / low.rolling(20).min()
    r10 = (high.rolling(10).max() - low.rolling(10).min()) / low.rolling(10).min()
    cond_contraction = (r60 > r20) & (r20 > r10) & (r10 < 0.12)
    v50 = vol.rolling(50).mean(); v10 = vol.rolling(10).mean()
    cond_volume = v10 < v50 * 0.8
    vcp = (cond_trend & cond_contraction & cond_volume)
    rs = close / close.shift(63) - 1
    # align to futures dates
    vcp_arr = vcp.reindex(idx).fillna(False).values
    rs_arr = rs.reindex(idx).values
    ret_arr = ret.values
    arr = np.zeros(ret_arr.shape)
    N = 20
    months = idx.to_period("M"); daymap = pd.Series(np.arange(len(idx)), index=idx)
    for m, day_pos in daymap.groupby(months):
        prev_end = m.to_timestamp("M") - pd.offsets.MonthEnd(1)
        sig_dates = idx[idx <= prev_end]
        if len(sig_dates) == 0:
            continue
        sig_row = int(daymap.loc[sig_dates[-1]])
        v = vcp_arr[sig_row]; r = rs_arr[sig_row]
        elig = [i for i in range(len(S)) if bool(v[i]) and np.isfinite(r[i])]
        if not elig:
            continue
        sel = sorted(elig, key=lambda i: -r[i])[:N]
        for d in day_pos.values:
            arr[d, sel] = 1.0 / len(sel)
    close_mat = fut.values

    def apply_stop(arr, stop=-0.07):
        eff = np.zeros_like(arr)
        n_days, n_sym = arr.shape
        for j in range(n_sym):
            entry = None; in_pos = False; stopped = False
            p = arr[:, j]; price = close_mat[:, j]
            for d in range(n_days):
                w = p[d]
                if w > 0:
                    if not in_pos:
                        entry = price[d - 1] if d > 0 else price[d]
                        in_pos = True; stopped = False; eff[d, j] = w
                    else:
                        if stopped:
                            eff[d, j] = 0.0
                        else:
                            cum = price[d] / entry - 1 if entry else 0.0
                            if cum <= stop:
                                eff[d, j] = w; stopped = True
                            else:
                                eff[d, j] = w
                else:
                    in_pos = False; stopped = False; eff[d, j] = 0.0
        return eff

    arr_stop = apply_stop(arr, -0.07)

    # regime filter TAIEX > 200MA
    taiex_c = pd.read_csv("data/finmind/market/TAIEX.csv", parse_dates=["date"]).set_index("date")["close"].reindex(idx).ffill()
    regime = (taiex_c > taiex_c.rolling(200).mean()).shift(1).fillna(False).reindex(idx).values
    arr = arr * regime[:, None]
    arr_stop = arr_stop * regime[:, None]
    port = (arr * ret_arr).sum(axis=1)
    port_stop = (arr_stop * ret_arr).sum(axis=1)
    turn_stop = np.abs(np.diff(np.concatenate([[np.zeros(len(S))], arr_stop]), axis=0)).sum(axis=1)
    port_stop_net = port_stop - turn_stop * 2 / 10000
    turnover = np.abs(np.diff(np.concatenate([[np.zeros(len(S))], arr]), axis=0)).sum(axis=1)
    port_net = port - turnover * 2 / 10000
    taiex_ret = taiex_c.pct_change().fillna(0.0)
    for name, r in [("H2a", pd.Series(port_net, index=idx)), ("H2b", pd.Series(port_stop_net, index=idx)), ("TAIEX", taiex_ret)]:
        out = {}
        for label, sl in [("full", slice(None, None)), ("is", slice(None, "2021-12-31")), ("oos", slice("2022-01-01", None))]:
            rr = r.loc[sl].dropna(); out.update({f"{label}_{k}": round(v, 4) for k, v in performance(rr).items()})
        print(name, out)
    out = Path("reports/agent_research/2026-11-18_H2a"); out.mkdir(parents=True, exist_ok=True)
    pd.Series(port_net, index=idx).to_csv(out / "returns.csv", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
