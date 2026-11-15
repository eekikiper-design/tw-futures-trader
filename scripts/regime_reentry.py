#!/usr/bin/env python3
"""Regime-dependent re-entry vs fixed 20d rebalance（as-of 龍頭）。"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, "scripts")
from sector_stops import load_prices, metrics, simulate  # noqa: E402


def snapshot_targets() -> dict:
    leaders = pd.read_csv("data/asof/asof_leaders.csv", dtype={"symbol": str})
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
        out[day] = [x[2] for x in sectors[:3]]
    return out


def main() -> int:
    snapshots = snapshot_targets()
    dates = pd.DatetimeIndex(pd.read_csv("data/finmind/market/TAIEX.csv", parse_dates=["date"])["date"])
    dates = dates[(dates >= "2015-01-05") & (dates <= "2022-12-30")].sort_values()
    market = pd.read_csv("data/finmind/market/MTX.csv", parse_dates=["date"]).set_index("date")["close"].reindex(dates).ffill()
    regime = (market > market.rolling(100, min_periods=50).mean()).shift(1).fillna(False).astype(bool)
    snapshot_dates = set(pd.to_datetime(list(snapshots)))
    symbols = sorted({s for v in snapshots.values() for s in v})
    prices = load_prices(Path("data/asof/prices"), symbols)

    baseline = {
        d.strftime("%Y-%m-%d"): (snapshots[d.strftime("%Y-%m-%d")] if bool(regime.get(d, False)) else [])
        for d in dates if d in snapshot_dates
    }
    dynamic = {}
    latest = []
    prev_off = None
    for day in dates:
        key = day.strftime("%Y-%m-%d")
        on = bool(regime.get(day, False))
        if key in snapshots:
            latest = snapshots[key]
        target = latest if on else []
        if prev_off is True and on:
            # re-entry immediately on the first risk-on day after risk-off
            dynamic[key] = list(latest)
        elif not on:
            dynamic[key] = []
        elif key in snapshots:
            dynamic[key] = list(latest)
        prev_off = (not on)
    # remove duplicate consecutive empty / unchanged entries
    clean = {}
    prev = None
    for k in sorted(set(dynamic) | set(baseline)):
        if k in dynamic:
            v = dynamic[k]
        else:
            v = baseline.get(k, [])
        if v != prev:
            clean[k] = v
            prev = v

    rebalance_dates = set(pd.to_datetime(list(clean)))
    out = Path("reports/regime_reentry"); out.mkdir(parents=True, exist_ok=True)
    rows = []
    for label, targets in [("fixed20", baseline), ("dynamic", clean)]:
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
