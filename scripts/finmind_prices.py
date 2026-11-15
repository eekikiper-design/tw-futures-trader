#!/usr/bin/env python3
"""FinMind 日線價格抓取（33 檔，每檔一次）。"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
from typing import List

import pandas as pd

from tw_futures.intel.finmind import FinMindClient, FinMindRateLimited
from tw_futures.research import SectorRegistry


def load_dotenv():
    try:
        from dotenv import load_dotenv as _load
    except ImportError:
        return
    _load(Path(__file__).resolve().parents[1] / ".env")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2023-01-03")
    parser.add_argument("--end", default="2026-11-13")
    parser.add_argument("--sectors", default="config/sectors.yaml")
    parser.add_argument("--out", default="data/finmind/prices")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    load_dotenv()
    registry = SectorRegistry.load(args.sectors)
    symbols = sorted({m.symbol for s in registry.all() for m in s.members})
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    client = FinMindClient()
    usage = client.usage()
    print(f"usage before: {usage.user_count}/{usage.api_request_limit}")

    downloaded, skipped, failed = [], [], []
    try:
        for symbol in symbols:
            path = out / f"{symbol}.csv"
            if path.exists() and not args.force:
                skipped.append(symbol)
                continue
            try:
                rows = client.fetch_price(symbol, date.fromisoformat(args.start), date.fromisoformat(args.end))
                pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8")
                downloaded.append(symbol)
                print(f"{symbol}: {len(rows)} rows")
            except FinMindRateLimited as exc:
                failed.append((symbol, str(exc)))
                print(f"STOP: {exc}")
                break
            except Exception as exc:
                failed.append((symbol, f"{type(exc).__name__}: {exc}"))
                print(f"ERROR {symbol}: {exc}")
    finally:
        usage = client.usage()
        print(f"usage after: {usage.user_count}/{usage.api_request_limit}")
    print(f"downloaded={len(downloaded)} skipped={len(skipped)} failed={len(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
