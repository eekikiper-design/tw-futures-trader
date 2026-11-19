#!/usr/bin/env python3
"""basis 回歸「集中部位」組合模擬：K 個槽位、每筆部位 = X% 帳戶名目。"""

from __future__ import annotations

import pandas as pd
import numpy as np


def load_trades() -> pd.DataFrame:
    df = pd.read_csv("reports/basis_trades_detail.csv", dtype={"symbol": str})
    df["entry_date"] = pd.to_datetime(df["entry_date"])
    df["exit_date"] = pd.to_datetime(df["exit_date"])
    # 每筆 basis 收斂（%）- 0.4% 成本 = 淨報酬（對名目）
    df["pnl_pct"] = (df["entry_basis%"] - df["exit_basis%"]) / 100 - 0.004
    return df.sort_values("entry_date").reset_index(drop=True)


def simulate(df: pd.DataFrame, K: int, X: float, equity: float = 3_600_000):
    open_slots = []  # list of dict(exit, notional, pnl_pct)
    eq = equity
    curve = []
    done = 0
    for _, t in df.iterrows():
        # 結算已到期的部位（exit_date <= entry_date）
        for s in list(open_slots):
            if s["exit"] <= t["entry_date"]:
                eq += s["pnl_pct"] * s["notional"]
                done += 1
                open_slots.remove(s)
        if len(open_slots) < K:
            notional = X * eq
            open_slots.append({"exit": t["exit_date"], "notional": notional, "pnl_pct": t["pnl_pct"]})
        curve.append(eq)
    eq = pd.Series(curve)
    # 收尾：結算未平倉
    for s in open_slots:
        eq.iloc[-1] += s["pnl_pct"] * s["notional"]
    r = eq.pct_change().fillna(0.0)
    years = (df.entry_date.max() - df.entry_date.min()).days / 365.25
    cagr = (eq.iloc[-1] / equity) ** (1 / years) - 1 if eq.iloc[-1] > 0 else -1
    sharpe = float(r.mean() / r.std(ddof=1) * np.sqrt(252)) if r.std(ddof=1) > 0 else 0
    mdd = float((eq / eq.cummax() - 1).min())
    return {"cagr": cagr, "sharpe": sharpe, "mdd": mdd, "final": eq.iloc[-1] / equity, "trades": done}


def main() -> int:
    df = load_trades()
    print("=== basis 回歸「集中部位」組合（360 萬，10 日週期，含 0.4% 成本）===\n")
    for K in (2, 3):
        for X in (0.20, 0.25, 0.30):
            s = simulate(df, K, X)
            print(f"K={K}檔 X={X:.0%}部位: CAGR={s['cagr']:.1%} Sharpe={s['sharpe']:.2f} MDD={s['mdd']:.1%} 終值={s['final']:.2f}x")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
