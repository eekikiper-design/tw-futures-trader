#!/usr/bin/env python3
"""VCP 小型個股期貨(100股)可執行回測：口數 sizing + 保證金 + 2.5x 槓桿。"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, "scripts")
from vcp_trade_rr import atr_series, load, strict_setup

MULT = 100
CAPITAL = 2_000_000.0
RISK_PCT = 0.005
LEVERAGE = 2.5
MAX_POS = 10


def mini_universe() -> list[str]:
    m = pd.read_csv("data/margin/stock_margining.csv", dtype={"underlying_code": str})
    mini = m[m["name"].str.contains("小型", na=False)]
    asof = set(pd.read_csv("data/asof/universe.csv", dtype={"symbol": str})["symbol"])
    return sorted(set(mini["underlying_code"]) & asof)


def margin_map() -> dict[str, float]:
    m = pd.read_csv("data/margin/stock_margining.csv", dtype={"underlying_code": str})
    return {str(r.underlying_code): float(r.initial_rate) for r in m.itertuples()}


def listing_map() -> dict[str, pd.Timestamp]:
    df = pd.read_csv("data/taifex/mini_listing.csv", dtype={"underlying_code": str}, parse_dates=["first_date"])
    return {str(r.underlying_code): r.first_date for r in df.itertuples()}


def main() -> int:
    S = mini_universe()
    margins = margin_map()
    listing = listing_map()
    print("mini universe:", len(S))
    o, h, l, c, v = load()
    fut = pd.read_csv("data/taifex/continuous/2330.csv", parse_dates=["date"]).set_index("date")
    # 個股期貨 continuous per-share 價格（與現股一致，故直接沿用現股報酬近似，但用期貨 adj_close 更準）
    adj = {}
    for s in S:
        p = Path(f"data/taifex/continuous/{s}.csv")
        if p.exists():
            df = pd.read_csv(p, usecols=["date", "adj_close"], parse_dates=["date"]).dropna()
            adj[s] = df.set_index("date")["adj_close"]
    fut = pd.DataFrame(adj).sort_index()
    S = [s for s in S if s in fut.columns]
    o = o[S]; h = h[S]; l = l[S]; c = c[S]; v = v[S]
    setup = strict_setup(c, h, l, v)
    rs = c / c.shift(63) - 1
    common = fut.index.intersection(c.index)
    fut = fut.loc[common]; o = o.loc[common]; h = h.loc[common]; l = l.loc[common]; c = c.loc[common]; v = v.loc[common]
    setup = setup.loc[common]; rs = rs.loc[common]
    ret = fut[S].pct_change().fillna(0.0)
    idx = common
    dates = list(idx)
    data = {s: {"o": o[s].values, "h": h[s].values, "l": l[s].values, "c": c[s].values,
                "atr": atr_series(h[s], l[s], c[s]).values, "setup": setup[s].values, "rs": rs[s].values,
                "px": fut[s].values} for s in S}
    cash = CAPITAL; open_pos = {}; entries = 0; eq = []; pnls = []
    for d in range(1, len(dates)):
        # exits
        for s in list(open_pos):
            p = open_pos[s]
            px = data[s]["px"][d]; lo = data[s]["l"][d]; cl = data[s]["c"][d]; at = data[s]["atr"][d]
            if np.isnan(px):
                continue
            if not p["be"] and cl >= p["entry"] + p["risk"]:
                p["be"] = True
            if p["be"] and np.isfinite(at):
                p["trail"] = max(p["trail"], cl - 4 * at)
            exit_px = None
            if lo <= p["trail"]:
                exit_px = p["trail"]
            elif (d - p["eidx"]) >= 60:
                exit_px = px
            if exit_px is not None:
                pnl = (exit_px - p["entry"]) * p["shares"]
                cash += pnl - (p["entry"] + exit_px) * p["shares"] * 10 / 1e4
                pnls.append(pnl)
                if len(pnls) <= 8:
                    print(f"  trade {s}: entry={p['entry']:.1f} shares={p['shares']} exit={exit_px:.1f} pnl={pnl:,.0f}")
                del open_pos[s]
        # entries
        if len(open_pos) < MAX_POS:
            cand = [s for s in S if data[s]["setup"][d - 1] and dates[d - 1] >= listing.get(s, pd.Timestamp("2100-01-01"))]
            if cand:
                rv = {s: data[s]["rs"][d - 1] for s in cand if np.isfinite(data[s]["rs"][d - 1])}
                if rv:
                    thr = np.quantile(list(rv.values()), 0.5)
                    cand = [s for s, r in rv.items() if r >= thr]
                    cand = sorted(cand, key=lambda s: -rv[s])
                    for s in cand:
                        if len(open_pos) >= MAX_POS:
                            break
                        entry = data[s]["o"][d]
                        if not np.isfinite(entry) or entry <= 0:
                            continue
                        stop = entry * 0.95; risk = entry - stop
                        if risk <= 0:
                            continue
                        risk_amt = cash * RISK_PCT
                        desired_shares = risk_amt / risk
                        contracts = int(desired_shares // MULT)
                        notional_per = MULT * entry
                        max_c = int((cash * LEVERAGE) // notional_per) if notional_per > 0 else 0
                        contracts = min(contracts, max_c)
                        if contracts <= 0:
                            continue
                        mr = margins.get(s, 0.135)
                        while contracts > 0 and contracts * notional_per * mr > cash:
                            contracts -= 1
                        if contracts <= 0:
                            continue
                        shares = contracts * MULT
                        open_pos[s] = {"entry": entry, "shares": shares, "risk": risk, "trail": stop, "be": False, "eidx": d}
                        entries += 1
        eq.append(cash / CAPITAL)
    eq = pd.Series(eq, index=dates[1:])
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    cagr = eq.iloc[-1] ** (1 / years) - 1 if years > 0 and eq.iloc[-1] > 0 else 0.0
    r = eq.pct_change().fillna(0.0)
    sharpe = float(r.mean() / r.std(ddof=1) * np.sqrt(252)) if r.std(ddof=1) > 0 else 0.0
    dd = float((eq / eq.cummax() - 1).min())
    import numpy as _np
    _p = _np.array(pnls)
    print(f"entries={entries} closed={len(pnls)} total_pnl={_p.sum():,.0f} wins={(_p>0).mean():.1%} CAGR={cagr:.2%} Sharpe={sharpe:.2f} MDD={dd:.1%} final={eq.iloc[-1]:.2f}x")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
