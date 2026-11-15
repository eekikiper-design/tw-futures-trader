#!/usr/bin/env python3
"""比較 as-of 龍頭 vs 今天的龍頭（price-only, 20d rebalance, 12% trailing）。"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

sys.path.insert(0, "scripts")
from sector_stops import load_prices, metrics, simulate  # noqa: E402


def build_panel(prices: dict, sector_map: dict, dates: pd.DatetimeIndex) -> pd.DataFrame:
    rows = []
    for symbol, frame in prices.items():
        frame = frame.copy()
        frame["turnover_20d"] = frame["close"].rolling(20, min_periods=15).mean() * frame["volume"]
        frame["ret20"] = frame["close"] / frame["close"].shift(19) - 1
        frame["above"] = frame["close"] > frame["close"].rolling(20, min_periods=15).mean()
        sub = frame.reindex(dates)
        for day, row in sub.iterrows():
            if pd.isna(row.get("ret20")) or pd.isna(row.get("turnover_20d")):
                continue
            rows.append({"date": day.strftime("%Y-%m-%d"), "symbol": symbol, "sector": sector_map.get(symbol), "turnover_20d": float(row["turnover_20d"]), "ret20": float(row["ret20"]), "above": bool(row["above"])})
    return pd.DataFrame(rows)


def make_targets(panel: pd.DataFrame, top_n: int = 3, flows: pd.DataFrame | None = None, mode: str = "price") -> dict:
    flow_map = {}
    if flows is not None and mode == "blended":
        for _, row in flows.iterrows():
            flow_map[(str(row["date"]), str(row["sector"]))] = (float(row["flow_ratio"]), float(row["inst_score"]))
    targets = {}
    for day, group in panel.groupby("date"):
        sectors = []
        for sector, sec in group.groupby("sector"):
            if not sector:
                continue
            sec = sec.sort_values("turnover_20d", ascending=False).head(3)
            leader = sec.iloc[0]
            price_score = float(np.tanh(float(sec.ret20.mean()) / 0.10))
            flow_ratio, inst_score = flow_map.get((str(day), str(sector)), (float("nan"), float("nan")))
            if mode == "blended":
                if pd.isna(flow_ratio) or flow_ratio <= 0:
                    continue
                score = 0.6 * price_score + 0.4 * inst_score
                if score < 0.2:
                    continue
            else:
                score = price_score
                if score <= 0:
                    continue
            if leader.ret20 > 0 and leader.above:
                sectors.append((score, sector, str(leader.symbol)))
        sectors.sort(reverse=True)
        targets[day] = [s[2] for s in sectors[:top_n]]
    return targets


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--flow-mode", choices=["price", "blended"], default="price")
    args = parser.parse_args()
    dates = pd.read_csv("data/finmind/market/TAIEX.csv", parse_dates=["date"])["date"]
    dates = pd.DatetimeIndex(dates[(dates >= "2015-01-05") & (dates <= "2022-12-30")].sort_values())
    rebalance_dates = set(dates[::20][:-1])
    market = pd.read_csv("data/finmind/market/MTX.csv", parse_dates=["date"]).set_index("date")["close"]
    market = market.reindex(dates).ffill()
    regime = (market > market.rolling(100, min_periods=50).mean()).shift(1).fillna(False)

    raw = yaml.safe_load(Path("config/sectors.yaml").read_text(encoding="utf-8"))["sectors"]
    sector_map = {str(m["symbol"]): sid for sid, sec in raw.items() for m in sec["members"]}
    fixed_symbols = sorted({str(s) for sec in raw.values() for s in sec["leaders"]})
    asof = pd.read_csv("data/asof/asof_leaders.csv", dtype={"symbol": str})
    asof_symbols = sorted(asof.symbol.unique())

    asof_prices = load_prices(Path("data/asof/prices"), asof_symbols)
    fixed_prices = load_prices(Path("data/finmind_2015_2022/prices"), fixed_symbols)
    asof_panel = build_panel(asof_prices, sector_map, dates)
    fixed_panel = build_panel(fixed_prices, sector_map, dates)
    flows = pd.read_csv("data/asof/flows.csv", dtype={"date": str, "sector": str}) if Path("data/asof/flows.csv").exists() else None
    asof_targets = make_targets(asof_panel, flows=flows, mode=args.flow_mode)
    fixed_targets = make_targets(fixed_panel, flows=None, mode="price")
    # risk_off -> cash
    for day in list(asof_targets):
        if not bool(regime.get(pd.Timestamp(day), False)):
            asof_targets[day] = []
    for day in list(fixed_targets):
        if not bool(regime.get(pd.Timestamp(day), False)):
            fixed_targets[day] = []

    out = Path("reports/asof_rotation"); out.mkdir(parents=True, exist_ok=True)
    runs = [("asof", asof_prices, asof_targets)]
    if args.flow_mode == "price":
        runs.append(("fixed", fixed_prices, fixed_targets))
    rows = []
    for label, prices, targets in runs:
        daily, stops = simulate(prices, dates, rebalance_dates, targets, 0.12, 0.12, 5.0)
        rows.append({"version": label, **metrics(daily), "stops": len(stops)})
        daily.to_csv(out / f"{label}_{args.flow_mode}_daily.csv", encoding="utf-8")
    pd.DataFrame(rows).to_csv(out / "metrics.csv", index=False, encoding="utf-8")
    print(pd.DataFrame(rows).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
