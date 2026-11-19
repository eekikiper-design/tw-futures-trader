#!/usr/bin/env python3
"""期現基差套利「盯盤流程」示範：每日掃近 N 日結算 → 訊號 → 資金 → 進場 → 結算出場。

注意：basis 為日線（phantom），本腳本示範「營運流程與資金調度」，非真實獲利。
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from tw_futures.research.cash_carry import CashCarryConfig, CashCarryEngine


def build_frame() -> pd.DataFrame:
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
        g = g.assign(spot=s.values, basis=g.front_close.values - s.values)
        g = g.dropna(subset=["basis"])
        g["basis_pct"] = g.basis / g.spot
        g["days_to_expiry"] = (g.expiry - g.date).dt.days
        rows.append(g[["date", "symbol", "expiry", "front_close", "spot", "basis_pct", "days_to_expiry"]])
    return pd.concat(rows).sort_values("date")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--capital", type=float, default=3_600_000)
    ap.add_argument("--threshold", type=float, default=0.003)
    ap.add_argument("--window", type=int, default=40)
    args = ap.parse_args()

    margin = pd.read_csv("data/margin/stock_margining.csv", dtype={"underlying_code": str})
    margin_map = {str(r.underlying_code): float(r.initial_rate) for r in margin.itertuples()}
    cfg = CashCarryConfig(capital=args.capital, threshold=args.threshold, window_days=args.window)
    eng = CashCarryEngine(cfg, margin_map)

    frame = build_frame()
    elig = frame[(frame.days_to_expiry >= 1) & (frame.days_to_expiry <= args.window) & (frame.basis_pct >= args.threshold)]
    by_date = {d: g for d, g in elig.groupby(elig.date.dt.date)}
    dates = sorted(frame.date.dt.date.unique())

    log = []
    for d in dates:
        sub = by_date.get(d, pd.DataFrame())
        ev = eng.step(d, sub)
        if ev["entered"] or ev["exits"]:
            log.append((d, len(ev["entered"]), len(ev["exits"]), ev["open_positions"], round(ev["cash"], 0)))

    lg = pd.DataFrame(log, columns=["date", "entered", "exited", "open", "cash"])
    lg["month"] = lg.date.astype(str).str[:7]
    monthly = lg.groupby("month").agg(entered=("entered", "sum"), exited=("exited", "sum"))
    print(f"資金 {args.capital:,.0f}，門檻 basis>{args.threshold:.2%}，近 {args.window} 日結算才掃描")
    print(f"合格訊號總數 {len(elig)}，實際進場 {lg.entered.sum()} 筆，結算 {lg.exited.sum()} 筆")
    print(f"資金利用率（未結算占用 / 總資金）：中位 {1 - (lg.cash.median()/args.capital):.0%}")
    print("\n每月進場/出場（近 3 年）：")
    print(monthly.tail(36).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
