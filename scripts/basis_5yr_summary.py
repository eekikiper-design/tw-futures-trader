#!/usr/bin/env python3
"""basis 回歸策略：最近 5 年概推（日線 phantom，僅供參考）。"""

from __future__ import annotations

import numpy as np
import pandas as pd


def load_trades() -> pd.DataFrame:
    df = pd.read_csv("reports/basis_trades_detail.csv", dtype={"symbol": str})
    df["entry_date"] = pd.to_datetime(df["entry_date"])
    df["exit_date"] = pd.to_datetime(df["exit_date"])
    df["pnl_pct"] = (df["entry_basis%"] - df["exit_basis%"]) / 100 - 0.004
    return df.sort_values("entry_date").reset_index(drop=True)


def simulate(df, K, X, equity=3_600_000):
    open_slots = []
    eq = equity; curve = []; done = 0
    for _, t in df.iterrows():
        for s in list(open_slots):
            if s["exit"] <= t["entry_date"]:
                eq += s["pnl_pct"] * s["notional"]; done += 1; open_slots.remove(s)
        if len(open_slots) < K:
            open_slots.append({"exit": t["exit_date"], "notional": X * eq, "pnl_pct": t["pnl_pct"]})
        curve.append(eq)
    for s in open_slots:
        eq += s["pnl_pct"] * s["notional"]
    return pd.Series(curve, index=df.entry_date)


def main() -> int:
    df = load_trades()
    start = pd.Timestamp("2021-11-19")
    d5 = df[df.entry_date >= start].reset_index(drop=True)
    years = (d5.exit_date.max() - d5.entry_date.min()).days / 365.25

    # 1) 每筆交易統計
    pnl = d5.pnl_pct.values
    wins = pnl[pnl > 0]; losses = pnl[pnl <= 0]
    pf = wins.sum() / abs(losses.sum()) if len(losses) and losses.sum() != 0 else float("inf")

    # 2) 集中組合（K=3, X=25%）
    eq = simulate(d5, K=3, X=0.25)
    ret = eq.pct_change().fillna(0.0)
    cagr = (eq.iloc[-1] / 3_600_000) ** (1 / years) - 1 if eq.iloc[-1] > 0 else -1
    sharpe = float(ret.mean() / ret.std(ddof=1) * np.sqrt(252)) if ret.std(ddof=1) > 0 else 0
    mdd = float((eq / eq.cummax() - 1).min())
    calmar = cagr / abs(mdd) if mdd != 0 else float("inf")

    print("=== basis 回歸策略 5 年概推（2021-11 ~ 2026-11，日線 phantom）===\n")
    print(f"期間：{d5.entry_date.min().date()} ~ {d5.exit_date.max().date()}（{years:.1f} 年）")
    print(f"交易筆數：{len(d5)}")
    print(f"勝率：{np.mean(pnl>0):.1%}")
    print(f"平均每筆淨利（對名目）：{pnl.mean():+.3%}")
    print(f"Profit Factor：{pf:.2f}")
    print(f"最大單筆虧損（對名目）：{pnl.min():+.3%}")
    print()
    print(f"--- 集中組合（K=3 檔、每筆部位 25% 名目、360 萬起）---")
    print(f"年化報酬 CAGR：{cagr:.1%}")
    print(f"夏普比率 Sharpe：{sharpe:.2f}")
    print(f"最大回撤 MDD：{mdd:.1%}")
    print(f"Calmar 比率（CAGR/|MDD|）：{calmar:.2f}")
    print(f"終值倍數：{eq.iloc[-1]/3_600_000:.2f}x")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
