#!/usr/bin/env python3
"""Regime-dependent re-entry：每日 risk_off 出場 + 翻轉 re-entry + 5 日 fast window。"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, "scripts")
from sector_stops import load_prices, metrics, simulate  # noqa: E402


def load_snapshots(path: str) -> dict:
    leaders = pd.read_csv(path, dtype={"symbol": str})
    out = {}
    for day, group in leaders.groupby("date"):
        sectors = []
        for sector, sec in group.groupby("sector"):
            sec = sec.sort_values("turnover_20d", ascending=False)
            leader = sec.iloc[0]
            score = float(sec.head(3).ret20.mean())
            if score > 0 and leader.ret20 > 0 and bool(leader.above_sma20):
                sectors.append((score, sector, str(leader.symbol)))
        sectors.sort(reverse=True)
        out[pd.Timestamp(day)] = [x[2] for x in sectors[:3]]
    return out


def target_at(day, snap_dates, snapshots, last):
    """latest snapshot <= day; return (target, last)."""
    idx = snap_dates.searchsorted(day, side="right") - 1
    if idx >= 0:
        return snapshots[snap_dates[idx]], snapshots[snap_dates[idx]]
    return last, last


def build_baseline(dates, regime, snap_dates, snapshots, normal_dates):
    targets = {}
    last = []
    for day in dates:
        key = day.strftime("%Y-%m-%d")
        on = bool(regime.get(day, False))
        if not on:
            if last:
                targets[key] = []
                last = []
            continue
        if day in normal_dates:
            target, last = target_at(day, snap_dates, snapshots, last)
            targets[key] = target
    return targets


def build_dynamic(dates, regime, snap_dates, snapshots, normal_dates, market, fast: bool = True):
    """normal 20d; off->on immediate; 20 trading days of 5d fast window."""
    targets = {}
    last = []
    next_rebalance = 20
    fast_until = None
    prev_on = None
    for i, day in enumerate(dates):
        key = day.strftime("%Y-%m-%d")
        on = bool(regime.get(day, False))
        if not on:
            if last:
                targets[key] = []
                last = []
            fast_until = None
            prev_on = False
            continue
        reentry = prev_on is False
        if reentry:
            target, last = target_at(day, snap_dates, snapshots, last)
            targets[key] = target
            window = market.iloc[max(0, i - 120):i + 1]
            drawdown = float(market.iloc[i] / window.max() - 1.0) if len(window) else 0.0
            if fast and drawdown <= -0.08:
                fast_until = i + 20
                next_rebalance = i + 5
            else:
                fast_until = None
                next_rebalance = i + 20
        elif i >= next_rebalance:
            if fast_until is not None and i < fast_until:
                # fast window: rebalance same group, do NOT re-select leaders
                targets[key] = list(last)
                next_rebalance = i + 5
            else:
                target, last = target_at(day, snap_dates, snapshots, last)
                targets[key] = target
                next_rebalance = i + 20
        prev_on = True
    return targets


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--regime-mode", choices=["sma100", "slope", "cross_slope", "three_state"], default="slope")
    parser.add_argument("--index-mode", choices=["mtx", "taiex", "both", "either"], default="both")
    parser.add_argument("--leaders", default="data/asof/asof_leaders.csv")
    parser.add_argument("--price-dir", default="data/asof/prices")
    parser.add_argument("--start", default="2015-01-05")
    parser.add_argument("--end", default="2022-12-30")
    args = parser.parse_args()
    snapshots = load_snapshots(args.leaders)
    snap_dates = pd.DatetimeIndex(sorted(snapshots))
    dates = pd.DatetimeIndex(pd.read_csv("data/finmind/market/TAIEX.csv", parse_dates=["date"])["date"])
    dates = dates[(dates >= args.start) & (dates <= args.end)].sort_values()
    market = pd.read_csv("data/finmind/market/MTX.csv", parse_dates=["date"]).set_index("date")["close"].reindex(dates).ffill()
    sma20 = market.rolling(20, min_periods=10).mean()
    sma60 = market.rolling(60, min_periods=30).mean()
    sma100 = market.rolling(100, min_periods=50).mean()
    taiex = pd.read_csv("data/finmind/market/TAIEX.csv", parse_dates=["date"]).set_index("date")["close"].reindex(dates).ffill()
    taiex_sma100 = taiex.rolling(100, min_periods=50).mean()
    taiex_bull = (taiex > taiex_sma100) & (taiex_sma100 > taiex_sma100.shift(10))

    above = market > sma100
    slope_up = sma100 > sma100.shift(10)
    if args.regime_mode == "sma100":
        mtx_bull = above
    elif args.regime_mode == "slope":
        mtx_bull = above & slope_up
    elif args.regime_mode == "cross_slope":
        mtx_bull = above & slope_up & (sma20 > sma60)
    else:
        confirmed = above.rolling(3, min_periods=3).sum() == 3
        mtx_bull = confirmed & slope_up & (sma20 > sma60)
    if args.index_mode == "mtx":
        bull = mtx_bull
    elif args.index_mode == "taiex":
        bull = taiex_bull
    elif args.index_mode == "both":
        bull = mtx_bull & taiex_bull
    else:
        bull = mtx_bull | taiex_bull
    regime = bull.shift(1).fillna(False).astype(bool)
    normal_dates = set(dates[::20])
    symbols = sorted({s for v in snapshots.values() for s in v})
    prices = load_prices(Path(args.price_dir), symbols)

    baseline = build_baseline(dates, regime, snap_dates, snapshots, normal_dates)
    dynamic_nofast = build_dynamic(dates, regime, snap_dates, snapshots, normal_dates, market, fast=False)
    dynamic = dynamic_nofast
    out = Path("reports/regime_reentry"); out.mkdir(parents=True, exist_ok=True)
    rows = []
    for label, targets in [("fixed20_daily_exit", baseline), ("dynamic_nofast", dynamic_nofast), ("dynamic_fast", dynamic)]:
        daily, stops = simulate(prices, dates, set(pd.to_datetime(list(targets))), targets, 0.12, 0.12, 5.0)
        rows.append({"version": label, **metrics(daily), "stops": len(stops)})
        daily.to_csv(out / f"{label}_daily.csv", encoding="utf-8")
        d = pd.DataFrame({"ret": daily, "year": dates.year})
        for y, g in d.groupby("year"):
            ret = g["ret"].fillna(0.0)
            eq = (1 + ret).cumprod(); dd = eq / eq.cummax() - 1
            print(label, y, round(float(eq.iloc[-1] - 1), 3), round(float(dd.min()), 3))
    result = pd.DataFrame(rows)
    result.to_csv(out / "metrics.csv", index=False, encoding="utf-8")
    print(result.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
