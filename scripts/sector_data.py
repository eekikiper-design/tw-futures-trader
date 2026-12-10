#!/usr/bin/env python3
"""板塊資料覆蓋報告 / Shioaji 股票 1 分 K 下載。

預設只做 coverage，不登入。
--download 才登入並補資料；只抓股票歷史 K 棒，不送單。
"""

from __future__ import annotations

import argparse
import time
from datetime import date
from pathlib import Path
from typing import List

import pandas as pd

from tw_futures.config import Config
from tw_futures.constants import TAIPEI
from tw_futures.data.shioaji_feed import date_chunks, kbars_to_frame
from tw_futures.research import SectorRegistry


def load_dotenv() -> None:
    try:
        from dotenv import load_dotenv as _load
    except ImportError:
        return
    _load(Path(__file__).resolve().parents[1] / ".env")


def coverage(registry: SectorRegistry, bars_dir: Path, start: date, end: date) -> List[dict]:
    rows = []
    for sector in registry.all():
        available = []
        missing = []
        partial = []
        for member in sector.members:
            path = bars_dir / f"{member.symbol}.csv"
            if path.exists() and path.stat().st_size > 0:
                available.append(member.symbol)
                try:
                    ts = pd.read_csv(path, usecols=["ts"])["ts"]
                    first = pd.to_datetime(ts.iloc[0]).date()
                    last = pd.to_datetime(ts.iloc[-1]).date()
                    if first > start or last < end:
                        partial.append(member.symbol)
                except Exception:
                    partial.append(member.symbol)
            else:
                missing.append(member.symbol)
        leaders_available = [s for s in sector.leaders if s in available]
        rows.append(
            {
                "sector": sector.sector_id,
                "name": sector.name,
                "covered": len(available),
                "members": len(sector.members),
                "leaders_covered": len(leaders_available),
                "leaders": len(sector.leaders),
                "full": len(available) - len(partial),
                "partial": partial,
                "available": available,
                "missing": missing,
            }
        )
    return rows


def print_coverage(rows: List[dict]) -> None:
    print(f"{'sector':<18} {'covered':>8} {'full':>5} {'leaders':>9}  missing / partial")
    for row in rows:
        print(
            f"{row['sector']:<18} {row['covered']}/{row['members']:<5} {row['full']:>5} "
            f"{row['leaders_covered']}/{row['leaders']:<4}  "
            f"{','.join(row['missing']) or '—'} / {','.join(row['partial']) or '—'}"
        )


def download_symbol(
    api,
    symbol: str,
    bars_dir: Path,
    start: date,
    end: date,
    chunk_days: int,
    sleep_sec: float,
) -> int:
    contract = api.contracts.get(symbol)
    if contract is None:
        print(f"SKIP {symbol}: no stock contract")
        return 0
    frames = []
    for chunk_start, chunk_end in date_chunks(start, end, chunk_days):
        kbars = api.kbars(
            contract=contract,
            start=chunk_start.isoformat(),
            end=chunk_end.isoformat(),
        )
        frame = kbars_to_frame(kbars)
        if not frame.empty:
            frames.append(frame)
        time.sleep(max(0.0, sleep_sec))
    if not frames:
        print(f"EMPTY {symbol}: no kbars")
        return 0
    merged = pd.concat(frames)
    existing_path = bars_dir / f"{symbol}.csv"
    if existing_path.exists():
        try:
            old = pd.read_csv(existing_path)
            old["ts"] = pd.to_datetime(old["ts"])
            old = old.set_index("ts")
            merged = pd.concat([old, merged])
        except Exception as exc:
            print(f"WARN {symbol}: existing file ignored ({exc})")
    merged.index = pd.to_datetime(merged.index, utc=True).tz_convert(TAIPEI)
    merged = merged[~merged.index.duplicated(keep="last")].sort_index()
    merged = merged[
        (merged.index.time >= pd.Timestamp("08:45").time())
        & (merged.index.time <= pd.Timestamp("13:45").time())
    ]
    out = merged.reset_index()
    out.to_csv(existing_path, index=False, encoding="utf-8")
    print(f"WROTE {symbol}: {len(merged)} rows")
    return len(merged)


def download(
    registry: SectorRegistry,
    bars_dir: Path,
    start: date,
    end: date,
    symbols: List[str],
    chunk_days: int,
    sleep_sec: float,
) -> None:
    import shioaji as sj

    cfg = Config.load("config/config.yaml")
    load_dotenv()
    if not cfg.shioaji.api_key or not cfg.shioaji.secret_key:
        raise SystemExit("缺少 SJ_API_KEY / SJ_SEC_KEY")
    api = sj.Shioaji(simulation=bool(cfg.shioaji.simulation))
    try:
        api.login(
            api_key=cfg.shioaji.api_key,
            secret_key=cfg.shioaji.secret_key,
            force_refresh=True,
        )
        for symbol in symbols:
            try:
                download_symbol(api, symbol, bars_dir, start, end, chunk_days, sleep_sec)
            except Exception as exc:
                print(f"ERROR {symbol}: {type(exc).__name__}: {exc}")
    finally:
        api.logout()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sectors", default="config/sectors.yaml")
    parser.add_argument("--bars-dir", default="data/bars")
    parser.add_argument("--start", default="2023-01-03")
    parser.add_argument("--end", default="2026-11-12")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--symbols", default="", help="逗號分隔；預設所有 missing")
    parser.add_argument("--chunk-days", type=int, default=29)
    parser.add_argument("--sleep", type=float, default=0.25)
    args = parser.parse_args()

    registry = SectorRegistry.load(args.sectors)
    bars_dir = Path(args.bars_dir)
    rows = coverage(registry, bars_dir, date.fromisoformat(args.start), date.fromisoformat(args.end))
    print_coverage(rows)

    if not args.download:
        return 0
    all_symbols = sorted({m.symbol for s in registry.all() for m in s.members})
    if args.symbols:
        targets = [s.strip() for s in args.symbols.split(",") if s.strip()]
    else:
        targets = sorted({m for row in rows for m in row["missing"]})
    unknown = [s for s in targets if s not in all_symbols]
    if unknown:
        raise SystemExit(f"unknown symbols: {unknown}")
    download(
        registry,
        bars_dir,
        date.fromisoformat(args.start),
        date.fromisoformat(args.end),
        targets,
        args.chunk_days,
        args.sleep,
    )
    print("\nafter download:")
    print_coverage(coverage(registry, bars_dir, date.fromisoformat(args.start), date.fromisoformat(args.end)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
