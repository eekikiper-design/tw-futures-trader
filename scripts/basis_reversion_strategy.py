#!/usr/bin/env python3
"""basis 均值回歸策略回測：尖峰進場 → 10 日/回歸出場 → 停損 → 含成本 → IS/OOS。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


def load_basis() -> pd.DataFrame:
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
        g["basis"] = (g.front_close - g.spot) / g.spot
        g["symbol"] = sym
        rows.append(g[["symbol", "date", "expiry", "basis"]])
    return pd.concat(rows)


def backtest(entry_thr=0.006, exit_days=10, stop_thr=0.012, cost=0.004) -> list[dict]:
    allf = load_basis()
    trades = []
    for (sym, exp), g in allf.groupby(["symbol", "expiry"]):
        g = g.sort_values("date").reset_index(drop=True)
        b = g.basis.values; n = len(b)
        i = 0
        while i < n:
            if b[i] <= entry_thr:
                i += 1; continue
            entry = b[i]; exit_idx = None; exit_b = None
            for j in range(i + 1, min(i + 1 + exit_days, n)):
                if b[j] <= 0:          # 完全回歸
                    exit_idx, exit_b = j, b[j]; break
                if b[j] >= stop_thr:    # 停損（續漲）
                    exit_idx, exit_b = j, b[j]; break
            if exit_idx is None:
                exit_idx, exit_b = min(i + exit_days, n - 1), b[min(i + exit_days, n - 1)]
            pnl = entry - exit_b - cost   # 空期貨+買現貨，basis 收斂賺
            trades.append({"symbol": sym, "entry_date": g.date.iloc[i], "exit_date": g.date.iloc[exit_idx],
                           "entry_basis": entry, "exit_basis": exit_b, "pnl": pnl})
            i = exit_idx + 1
    return trades


def stats(trades, label):
    if not trades:
        print(f"{label}: 無交易"); return
    r = np.array([t["pnl"] for t in trades])
    wins = r[r > 0]; losses = r[r <= 0]
    pf = wins.sum() / abs(losses.sum()) if len(losses) and losses.sum() != 0 else float("inf")
    # 年化：平均持有 ~10 交易日，資金週轉 365/10
    ann = r.mean() * (365 / 10)
    print(f"{label}: n={len(r)} win={np.mean(r>0):.1%} avg_pnl={r.mean():+.3%} median={np.median(r):+.3%} PF={pf:.2f} 年化(毛)={ann:.1%}")


def main() -> int:
    trades = backtest()
    df = pd.DataFrame(trades)
    df["is"] = pd.to_datetime(df.entry_date) <= pd.Timestamp("2021-12-31")
    stats([t for t in trades if pd.Timestamp(t["entry_date"]) <= pd.Timestamp("2021-12-31")], "IS")
    stats([t for t in trades if pd.Timestamp(t["entry_date"]) > pd.Timestamp("2021-12-31")], "OOS")
    stats(trades, "Full")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
