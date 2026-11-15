#!/usr/bin/env python3
"""離線資料覆蓋稽核：T86 / 股價 bars / 交易日曆。"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Dict, List, Set

import pandas as pd

from tw_futures.research import SectorRegistry


def day_dates(path: Path) -> Set[date]:
    ts = pd.to_datetime(pd.read_csv(path, usecols=["ts"])["ts"])
    mask = (
        (ts.dt.time >= pd.Timestamp("08:45").time())
        & (ts.dt.time <= pd.Timestamp("13:45").time())
    )
    return {d for d in ts[mask].dt.date if d.weekday() < 5}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bars-dir", default="data/bars")
    parser.add_argument("--t86-dir", default="data/twse/history/t86")
    parser.add_argument("--sectors", default="config/sectors.yaml")
    parser.add_argument("--start", default="2023-01-03")
    parser.add_argument("--end", default="2026-11-13")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    start = date.fromisoformat(args.start)
    end = date.fromisoformat(args.end)
    bars_dir = Path(args.bars_dir)
    calendar = sorted(
        d for d in day_dates(bars_dir / "2330.csv") if start <= d <= end
    )
    t86_dates = {
        pd.Timestamp(p.stem).date()
        for p in Path(args.t86_dir).glob("*.csv")
    }
    missing_t86 = [d for d in calendar if d not in t86_dates]

    registry = SectorRegistry.load(args.sectors)
    sectors: List[dict] = []
    for sector in registry.all():
        members = []
        for member in sector.members:
            path = bars_dir / f"{member.symbol}.csv"
            dates = day_dates(path) if path.exists() else set()
            covered = sum(1 for d in calendar if d in dates)
            members.append(
                {
                    "symbol": member.symbol,
                    "covered": covered,
                    "calendar": len(calendar),
                    "missing": len(calendar) - covered,
                }
            )
        sectors.append({"sector": sector.sector_id, "name": sector.name, "members": members})

    payload = {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "calendar_days": len(calendar),
        "t86": {
            "covered": len([d for d in t86_dates if start <= d <= end]),
            "missing": len(missing_t86),
            "first_missing": [d.isoformat() for d in missing_t86[:10]],
            "last_missing": [d.isoformat() for d in missing_t86[-10:]],
        },
        "sectors": sectors,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"calendar {start}~{end}: {len(calendar)} trading days")
        print(f"T86: {payload['t86']['covered']} covered, {payload['t86']['missing']} missing")
        for sector in sectors:
            print(f"\n[{sector['sector']}]")
            for m in sector["members"]:
                print(f"  {m['symbol']}: {m['covered']}/{m['calendar']} (missing {m['missing']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
