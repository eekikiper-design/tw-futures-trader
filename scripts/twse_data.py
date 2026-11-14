#!/usr/bin/env python3
"""抓 TWSE 官方類股指數 + 三大法人，輸出標準化 CSV。

支援單日或日期區間：
  python scripts/twse_data.py --date 2026-07-30
  python scripts/twse_data.py --start 2026-10-01 --end 2026-11-13
"""

from __future__ import annotations

import argparse
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List

import pandas as pd

from tw_futures.intel.twse import TwseClient, aggregate_sector_flow
from tw_futures.research import SectorRegistry


def load_closes(symbols, bars_dir: Path, day: date) -> Dict[str, float]:
    closes = {}
    for symbol in symbols:
        path = bars_dir / f"{symbol}.csv"
        if not path.exists():
            continue
        try:
            frame = pd.read_csv(path, usecols=["ts", "close"])
            frame["ts"] = pd.to_datetime(frame["ts"])
            frame = frame[frame["ts"].dt.date <= day]
            if not frame.empty:
                closes[symbol] = float(frame.iloc[-1]["close"])
        except Exception:
            continue
    return closes


def fetch_day(client: TwseClient, registry: SectorRegistry, day: date, bars_dir: Path) -> List[dict]:
    indices = client.sector_indices(day)
    flows = client.institutional(day)
    if not indices or not flows:
        return []
    by_name = {q.name: q for q in indices}
    all_symbols = sorted({m.symbol for s in registry.all() for m in s.members})
    closes = load_closes(all_symbols, bars_dir, day)
    rows = []
    for sector in registry.all():
        quote = by_name.get(sector.twse_index)
        aggregate = aggregate_sector_flow(sector, flows, closes=closes)
        rows.append(
            {
                "date": day.isoformat(),
                "sector": sector.sector_id,
                "name": sector.name,
                "twse_index": sector.twse_index,
                "index_close": quote.close if quote else None,
                "index_change_pct": quote.change_pct if quote else None,
                "foreign_net_shares": aggregate.foreign_net_shares,
                "trust_net_shares": aggregate.trust_net_shares,
                "dealer_net_shares": aggregate.dealer_net_shares,
                "total_net_shares": aggregate.total_net_shares,
                "net_value": aggregate.net_value,
                "coverage": f"{aggregate.coverage}/{aggregate.members}",
            }
        )
    return rows


def business_days(start: date, end: date) -> List[date]:
    days = []
    cursor = start
    while cursor <= end:
        if cursor.weekday() < 5:
            days.append(cursor)
        cursor += timedelta(days=1)
    return days


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=None, help="單日 YYYY-MM-DD")
    parser.add_argument("--start", default=None)
    parser.add_argument("--end", default=None)
    parser.add_argument("--sectors", default="config/sectors.yaml")
    parser.add_argument("--bars-dir", default="data/bars")
    parser.add_argument("--out", default="data/twse")
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--sleep", type=float, default=1.0)
    args = parser.parse_args()

    if args.date:
        days = [date.fromisoformat(args.date)]
    elif args.start and args.end:
        days = business_days(date.fromisoformat(args.start), date.fromisoformat(args.end))
    else:
        parser.error("需要 --date 或 --start/--end")

    registry = SectorRegistry.load(args.sectors)
    client = TwseClient(cache_dir=None if args.no_cache else Path(args.out))
    all_rows: List[dict] = []

    for day in days:
        try:
            rows = fetch_day(client, registry, day, Path(args.bars_dir))
        except Exception as exc:
            print(f"SKIP {day}: {type(exc).__name__}: {exc}")
            time.sleep(max(0.0, args.sleep))
            continue
        if not rows:
            print(f"EMPTY {day}")
            time.sleep(max(0.0, args.sleep))
            continue
        all_rows.extend(rows)
        print(
            f"{day}: " + ", ".join(
                f"{r['sector']}={r['total_net_shares']:,.0f}" for r in rows
            )
        )
        time.sleep(max(0.0, args.sleep))

    if all_rows:
        frame = pd.DataFrame(all_rows)
        out_dir = Path(args.out)
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / "sector_flows.csv"
        if path.exists():
            old = pd.read_csv(path)
            frame = pd.concat([old, frame], ignore_index=True)
            frame = frame.drop_duplicates(["date", "sector"], keep="last")
        frame = frame.sort_values(["date", "sector"])
        frame.to_csv(path, index=False, encoding="utf-8")
        print(f"wrote {path} ({len(frame)} rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
