#!/usr/bin/env python3
"""計算板塊熱力與龍頭候選（研究用，不下單）。"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Dict, Optional

import pandas as pd

from tw_futures.research import SectorHeatMonitor, SectorRegistry, SectorRotationPolicy


def load_daily_frame(symbol: str, bars_dir: Path, start: date, end: date) -> pd.DataFrame:
    path = bars_dir / f"{symbol}.csv"
    if not path.exists():
        raise FileNotFoundError(path)
    frame = pd.read_csv(path, usecols=["ts", "close", "volume"])
    frame["ts"] = pd.to_datetime(frame["ts"])
    frame = frame[
        (frame.ts.dt.time >= pd.Timestamp("08:45").time())
        & (frame.ts.dt.time <= pd.Timestamp("13:45").time())
    ]
    frame = frame[(frame.ts.dt.date >= start) & (frame.ts.dt.date <= end)]
    frame["day"] = frame.ts.dt.date
    daily = frame.groupby("day").agg(
        close=("close", "last"),
        volume=("volume", "sum"),
        bars=("close", "size"),
    )
    daily.index = pd.to_datetime(daily.index)
    daily = daily[daily["bars"] >= 60]
    return daily[["close", "volume"]]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sectors", default="config/sectors.yaml")
    parser.add_argument("--bars-dir", default="data/bars")
    parser.add_argument("--start", default="2023-01-03")
    parser.add_argument("--end", default="2026-11-12")
    parser.add_argument("--as-of", default=None)
    parser.add_argument("--confirm-days", type=int, default=3)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    registry = SectorRegistry.load(args.sectors)
    start = date.fromisoformat(args.start)
    end = date.fromisoformat(args.end)
    as_of = date.fromisoformat(args.as_of) if args.as_of else end
    bars_dir = Path(args.bars_dir)

    bars: Dict[str, pd.DataFrame] = {}
    for sector in registry.all():
        for symbol in sector.symbols:
            if symbol in bars:
                continue
            try:
                bars[symbol] = load_daily_frame(symbol, bars_dir, start, end)
            except FileNotFoundError:
                continue
    try:
        market = load_daily_frame("MTX", bars_dir, start, end)["close"]
    except FileNotFoundError:
        market = None

    monitor = SectorHeatMonitor(registry, bars, market=market, confirm_days=args.confirm_days)
    heats = monitor.compute(as_of)
    selected = SectorRotationPolicy(max_total=3, max_per_sector=1).select(heats)

    if args.json:
        payload = {
            "as_of": as_of.isoformat(),
            "sectors": [
                {
                    "sector": h.sector_id,
                    "name": h.name,
                    "status": h.status,
                    "score": round(h.score, 4),
                    "ret20": None if h.ret20 is None else round(h.ret20, 6),
                    "breadth": None if h.breadth is None else round(h.breadth, 4),
                    "coverage": f"{h.coverage}/{h.members}",
                    "confirmed": h.confirmed_inflow,
                    "leaders": [
                        {"symbol": l.symbol, "score": round(l.score, 4), "above_sma20": l.above_sma20}
                        for l in h.leaders
                    ],
                }
                for h in heats
            ],
            "selected": [l.symbol for l in selected],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(f"as_of={as_of}  sectors={len(heats)}  covered_symbols={len(bars)}")
    print(f"{'sector':<18} {'status':<10} {'score':>7} {'ret20':>8} {'breadth':>8} {'cov':>5} {'confirm':>7}  leaders")
    for h in heats:
        ret20 = "—" if h.ret20 is None else f"{h.ret20:.2%}"
        breadth = "—" if h.breadth is None else f"{h.breadth:.0%}"
        leaders = ", ".join(f"{l.symbol}:{l.score:.3f}" for l in h.leaders[:3])
        print(
            f"{h.sector_id:<18} {h.status:<10} {h.score:>7.3f} {ret20:>8} {breadth:>8} "
            f"{h.coverage}/{h.members:<3} {str(h.confirmed_inflow):>7}  {leaders}"
        )
    print("selected:", [l.symbol for l in selected] or "none")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
