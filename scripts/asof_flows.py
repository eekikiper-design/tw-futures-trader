#!/usr/bin/env python3
"""把 as-of 龍頭法人資料聚合成板塊 flow。"""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd


def main() -> int:
    leaders = pd.read_csv("data/asof/asof_leaders.csv", dtype={"symbol": str})
    price_dir = Path("data/asof/prices")
    inst_dir = Path("data/asof/institutional")
    rows = []
    for symbol in leaders.symbol.unique():
        pp = price_dir / f"{symbol}.csv"
        ip = inst_dir / f"{symbol}.csv"
        if not pp.exists() or not ip.exists():
            continue
        p = pd.read_csv(pp)
        if p.empty:
            continue
        p = p.rename(columns={"max": "high", "min": "low", "Trading_Volume": "volume"})
        p["date"] = pd.to_datetime(p["date"])
        p = p[["date", "close", "Trading_money"]].sort_values("date")
        i = pd.read_csv(ip)
        i["date"] = pd.to_datetime(i["date"])
        frame = p.merge(i, on="date", how="inner").sort_values("date")
        if frame.empty:
            continue
        frame["net_value"] = frame["total_net_shares"] * frame["close"]
        frame["net_value_20d"] = frame["net_value"].rolling(20, min_periods=15).sum()
        frame["turnover_20d"] = frame["Trading_money"].rolling(20, min_periods=15).sum()
        frame["symbol"] = symbol
        rows.append(frame[["date", "symbol", "net_value_20d", "turnover_20d"]])
    if not rows:
        raise SystemExit("no institutional rows")
    panel = pd.concat(rows, ignore_index=True)
    # attach as-of sector membership for that date
    leaders["date"] = pd.to_datetime(leaders["date"])
    merged = panel.merge(leaders[["date", "symbol", "sector"]], on=["date", "symbol"], how="inner")
    agg = (
        merged.groupby(["date", "sector"], as_index=False)
        .agg(net_value_20d=("net_value_20d", "sum"), turnover_20d=("turnover_20d", "sum"), members=("symbol", "nunique"))
    )
    agg["flow_ratio"] = agg["net_value_20d"] / agg["turnover_20d"].replace(0, float("nan"))
    agg["inst_score"] = agg["flow_ratio"].apply(lambda x: math.tanh(x / 0.05) if pd.notna(x) else float("nan"))
    agg.to_csv("data/asof/flows.csv", index=False, encoding="utf-8")
    print(agg.head().to_string(index=False))
    print("rows", len(agg))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
