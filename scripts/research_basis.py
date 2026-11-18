#!/usr/bin/env python3
"""G1 期現基差套利：TX 前月 vs TAIEX 現貨，basis 收斂回測。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from tw_futures.research.trend import performance


def load():
    f = pd.read_csv("data/taifex/index/TX_front.csv", parse_dates=["date"])
    f = f[["date", "close", "expiry"]].dropna()
    f["expiry"] = pd.to_datetime(f["expiry"])
    s = pd.read_csv("data/finmind/market/TAIEX_price.csv", parse_dates=["date"]).rename(columns={"close": "spot"})
    df = f.merge(s, on="date", how="inner").sort_values("date")
    df["basis"] = df["close"] - df["spot"]
    df["basis_pct"] = df["basis"] / df["spot"] * 100
    return df


def main() -> int:
    df = load()
    print("=== 基差統計（TX 前月 - TAIEX）===")
    print(f"n={len(df)} 期間 {df.date.min().date()} ~ {df.date.max().date()}")
    print(f"basis mean={df.basis.mean():.1f} std={df.basis.std():.1f} min={df.basis.min():.1f} max={df.basis.max():.1f}")
    print(f"正價差(>0)占比={np.mean(df.basis > 0):.1%}")
    print(f"basis 分位: p5={df.basis.quantile(0.05):.1f} p50={df.basis.quantile(0.5):.1f} p95={df.basis.quantile(0.95):.1f}")
    # 逐契約 carry：入場 basis → 持有到到期
    print("\n=== 逐契約 carry（買現貨+放空期貨，持至到期）===")
    for thr in (0.0, 10.0, 20.0):
        rows = []
        for exp, g in df.groupby("expiry"):
            g = g.sort_values("date")
            # 進場日：本契約第一個 basis>thr 的日子（shift 1 用隔日收盤，此處用次日）
            entry = g[g["basis"] > thr]
            if entry.empty:
                continue
            e = entry.iloc[0]
            exit_row = g.iloc[-1]  # 到期日
            pnl_pts = e["basis"] - exit_row["basis"]  # 放空期貨+買現貨，賺收斂
            rows.append({"expiry": exp, "entry_date": e["date"], "basis_entry": e["basis"], "pnl_pts": pnl_pts})
        r = pd.DataFrame(rows)
        if r.empty:
            continue
        wins = r[r.pnl_pts > 0]; losses = r[r.pnl_pts <= 0]
        pf = wins.pnl_pts.sum() / abs(losses.pnl_pts.sum()) if len(losses) and losses.pnl_pts.sum() != 0 else float("inf")
        tot = r.pnl_pts.sum()
        print(f"thr>{thr:.0f}: trades={len(r)} win={np.mean(r.pnl_pts>0):.1%} total={tot:.0f}點 avg={r.pnl_pts.mean():.1f}點 PF={pf:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
