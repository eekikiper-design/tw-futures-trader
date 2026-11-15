#!/usr/bin/env python3
"""As-of universe 覆蓋報告（目前只用來量化 survivorship/上市偏差）。"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from tw_futures.research import SectorRegistry


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sectors", default="config/sectors.yaml")
    parser.add_argument("--price-dir", default="data/finmind_2015_2022/prices")
    parser.add_argument("--out", default="data/universe")
    parser.add_argument("--start", default="2015-01-05")
    parser.add_argument("--end", default="2022-12-30")
    args = parser.parse_args()
    registry = SectorRegistry.load(args.sectors)
    sector_of = {}
    for sector in registry.all():
        for member in sector.members:
            sector_of[member.symbol] = sector.sector_id
    rows = []
    for symbol, sector_id in sorted(sector_of.items()):
        path = Path(args.price_dir) / f"{symbol}.csv"
        if not path.exists():
            rows.append({"symbol": symbol, "sector": sector_id, "first_date": None, "last_date": None, "days": 0, "eligible_at_start": False})
            continue
        frame = pd.read_csv(path, usecols=["date", "close"])
        frame["date"] = pd.to_datetime(frame["date"])
        frame = frame[(frame["date"] >= args.start) & (frame["date"] <= args.end)]
        rows.append({
            "symbol": symbol,
            "sector": sector_id,
            "first_date": frame["date"].min().date().isoformat() if len(frame) else None,
            "last_date": frame["date"].max().date().isoformat() if len(frame) else None,
            "days": int(len(frame)),
            "eligible_at_start": bool((frame["date"] <= pd.Timestamp(args.start) + pd.Timedelta(days=10)).any()),
        })
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(rows)
    frame.to_csv(out / "coverage.csv", index=False, encoding="utf-8")
    eligible = int(frame["eligible_at_start"].sum())
    print(f"eligible_at_start: {eligible}/{len(frame)}")
    print(frame.groupby("sector")["eligible_at_start"].agg(["sum", "count"]).to_string())
    print(frame[~frame.eligible_at_start].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
