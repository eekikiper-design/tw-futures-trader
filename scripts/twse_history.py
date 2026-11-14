#!/usr/bin/env python3
"""T86 歷史批次下載器 CLI（可續傳、標準化、可選 raw cache）。"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Dict

import pandas as pd

from tw_futures.intel import T86HistoryDownloader
from tw_futures.intel.twse import TwseClient
from tw_futures.research import SectorRegistry


def load_close_series(registry: SectorRegistry, bars_dir: Path) -> Dict[str, pd.Series]:
    symbols = {m.symbol for s in registry.all() for m in s.members}
    result = {}
    for symbol in symbols:
        path = bars_dir / f"{symbol}.csv"
        if not path.exists():
            continue
        try:
            frame = pd.read_csv(path, usecols=["ts", "close"])
            frame["ts"] = pd.to_datetime(frame["ts"])
            frame["day"] = frame["ts"].dt.date
            series = frame.groupby("day")["close"].last()
            series.index = pd.to_datetime(series.index)
            result[symbol] = series.astype(float)
        except Exception:
            continue
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2023-01-03")
    parser.add_argument("--end", default=date.today().isoformat())
    parser.add_argument("--sectors", default="config/sectors.yaml")
    parser.add_argument("--bars-dir", default="data/bars")
    parser.add_argument("--out", default="data/twse/history")
    parser.add_argument("--sleep", type=float, default=1.0)
    parser.add_argument("--max-days", type=int, default=None)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--raw-cache", action="store_true", help="另存原始 JSON（容量很大）")
    parser.add_argument("--workers", type=int, default=1, help="並行抓取數（建議 2-4，勿過高）")
    args = parser.parse_args()

    registry = SectorRegistry.load(args.sectors)
    out = Path(args.out)
    raw_dir = out / "raw" if args.raw_cache else None
    client = TwseClient(cache_dir=raw_dir, timeout=30.0, retries=2)
    downloader = T86HistoryDownloader(
        client,
        registry,
        out,
        sleep_sec=args.sleep,
        force=args.force,
    )
    summary = downloader.download(
        date.fromisoformat(args.start),
        date.fromisoformat(args.end),
        max_days=args.max_days,
        workers=args.workers,
    )
    t86_all = downloader.consolidate()
    closes = load_close_series(registry, Path(args.bars_dir))
    flows = downloader.build_sector_flows(closes)
    print(json.dumps(summary.to_dict(), ensure_ascii=False, indent=2))
    print(f"t86_all: {t86_all}")
    print(f"sector_flows: {flows}")
    return 0 if not summary.failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
