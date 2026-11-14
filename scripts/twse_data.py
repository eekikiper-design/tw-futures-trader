#!/usr/bin/env python3
"""抓 TWSE 官方類股指數 + 三大法人，輸出標準化 CSV。

只抓公開資料，不下單。
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
from typing import Dict

import pandas as pd

from tw_futures.intel.twse import (
    TwseClient,
    aggregate_sector_flow,
    parse_sector_indices,
)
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


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--sectors", default="config/sectors.yaml")
    parser.add_argument("--bars-dir", default="data/bars")
    parser.add_argument("--out", default="data/twse")
    parser.add_argument("--no-cache", action="store_true")
    args = parser.parse_args()

    day = date.fromisoformat(args.date)
    registry = SectorRegistry.load(args.sectors)
    client = TwseClient(cache_dir=None if args.no_cache else Path(args.out))

    indices = client.sector_indices(day)
    flows = client.institutional(day)
    by_name = {q.name: q for q in indices}
    all_symbols = sorted({m.symbol for s in registry.all() for m in s.members})
    closes = load_closes(all_symbols, Path(args.bars_dir), day)

    sector_rows = []
    for sector in registry.all():
        quote = by_name.get(sector.twse_index)
        aggregate = aggregate_sector_flow(sector, flows, closes=closes)
        sector_rows.append(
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

    out_dir = Path(args.out) / day.isoformat()
    out_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {
                "date": q.date.isoformat(),
                "name": q.name,
                "close": q.close,
                "change": q.change,
                "change_pct": q.change_pct,
            }
            for q in indices
        ]
    ).to_csv(out_dir / "sector_indices.csv", index=False, encoding="utf-8")
    pd.DataFrame(
        [
            {
                "date": f.date.isoformat(),
                "symbol": f.symbol,
                "name": f.name,
                "foreign_net_shares": f.foreign_net_shares,
                "trust_net_shares": f.trust_net_shares,
                "dealer_net_shares": f.dealer_net_shares,
                "total_net_shares": f.total_net_shares,
            }
            for f in flows
        ]
    ).to_csv(out_dir / "institutional.csv", index=False, encoding="utf-8")
    pd.DataFrame(sector_rows).to_csv(out_dir / "sector_flows.csv", index=False, encoding="utf-8")

    print(f"date={day} indices={len(indices)} institutional_rows={len(flows)}")
    for row in sector_rows:
        print(
            f"{row['sector']:<18} index={row['index_close']} "
            f"chg%={row['index_change_pct']} net_shares={row['total_net_shares']:,.0f} "
            f"net_value={row['net_value']} coverage={row['coverage']}"
        )
    print(f"wrote {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
