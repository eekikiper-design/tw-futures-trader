#!/usr/bin/env python3
"""basis 回歸策略：逐筆明細表（進場價/出場價/價差變化/損益，含實際價格）。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


def load_prices() -> pd.DataFrame:
    front = pd.read_csv("data/taifex/front/front_month.csv", parse_dates=["date", "expiry"], dtype={"symbol": str})
    spot = {}
    for p in Path("data/asof/prices_2015_2026").glob("*.csv"):
        d = pd.read_csv(p, usecols=["date", "close"], parse_dates=["date"])
        spot[p.stem] = d.set_index("date")["close"]
    spot = pd.DataFrame(spot).sort_index()
    rows = []
    for sym, g in front.groupby("symbol"):
        if sym not in spot.columns:
            continue
        s = spot[sym].reindex(g.date).ffill()
        g = g.assign(spot=s.values).dropna(subset=["spot"])
        g["symbol"] = sym
        rows.append(g[["symbol", "date", "expiry", "front_close", "spot"]])
    return pd.concat(rows)


def detail(entry_thr=0.006, exit_days=10, stop_thr=0.012, cost=0.004):
    allf = load_prices()
    trades = []
    for (sym, exp), g in allf.groupby(["symbol", "expiry"]):
        g = g.sort_values("date").reset_index(drop=True)
        b = ((g.front_close - g.spot) / g.spot).values
        n = len(g)
        i = 0
        while i < n:
            if b[i] <= entry_thr:
                i += 1; continue
            entry_i = i; exit_i = None
            for j in range(i + 1, min(i + 1 + exit_days, n)):
                if b[j] <= 0 or b[j] >= stop_thr:
                    exit_i = j; break
            if exit_i is None:
                exit_i = min(i + exit_days, n - 1)
            e, x = g.iloc[entry_i], g.iloc[exit_i]
            entry_basis = e.front_close - e.spot
            exit_basis = x.front_close - x.spot
            trades.append({
                "symbol": sym, "entry_date": e.date.date(), "entry_spot": round(e.spot, 1),
                "entry_fut": round(e.front_close, 1), "entry_basis%": round((entry_basis/e.spot)*100, 2),
                "exit_date": x.date.date(), "exit_spot": round(x.spot, 1), "exit_fut": round(x.front_close, 1),
                "exit_basis%": round((exit_basis/x.spot)*100, 2),
                "basis收斂(元)": round(entry_basis - exit_basis, 1),
                "毛利(元/口)": round((entry_basis - exit_basis) * 2000, 0),
                "淨利(元/口)": round(((entry_basis - exit_basis) - cost * e.spot) * 2000, 0),
            })
            i = exit_i + 1
    return pd.DataFrame(trades)


def main() -> int:
    df = detail()
    df.to_csv("reports/basis_trades_detail.csv", index=False, encoding="utf-8")
    print(f"共 {len(df)} 筆交易")
    print("\n最近 20 筆（逐筆明細）:")
    cols = ["symbol", "entry_date", "entry_spot", "entry_fut", "entry_basis%", "exit_date", "exit_spot", "exit_fut", "exit_basis%", "basis收斂(元)", "淨利(元/口)"]
    print(df[cols].tail(20).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
