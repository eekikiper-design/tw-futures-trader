#!/usr/bin/env python3
"""FinMind 三大法人歷史抓取（33 檔各一次）+ sector flows。"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path
from typing import Dict, List

import pandas as pd

from tw_futures.intel.finmind import FinMindClient, FinMindRateLimited
from tw_futures.intel.twse import InstitutionalFlow, aggregate_sector_flow
from tw_futures.research import SectorRegistry


def load_dotenv():
    try:
        from dotenv import load_dotenv as _load
    except ImportError:
        return
    _load(Path(__file__).resolve().parents[1] / ".env")


def load_close_series(registry: SectorRegistry, bars_dir: Path) -> Dict[str, pd.Series]:
    """支援 1-min bars（ts/close）或 FinMind 日線（date/close）。"""
    symbols = {m.symbol for s in registry.all() for m in s.members}
    result = {}
    for symbol in symbols:
        path = bars_dir / f"{symbol}.csv"
        if not path.exists():
            continue
        try:
            frame = pd.read_csv(path)
            date_col = "ts" if "ts" in frame.columns else "date"
            frame[date_col] = pd.to_datetime(frame[date_col])
            frame["day"] = frame[date_col].dt.date
            series = frame.groupby("day")["close"].last()
            series.index = pd.to_datetime(series.index)
            result[symbol] = series.astype(float)
        except Exception:
            continue
    return result


def save_symbol(rows: List[InstitutionalFlow], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {
                "date": r.date.isoformat(),
                "symbol": r.symbol,
                "foreign_net_shares": r.foreign_net_shares,
                "trust_net_shares": r.trust_net_shares,
                "dealer_net_shares": r.dealer_net_shares,
                "total_net_shares": r.total_net_shares,
            }
            for r in rows
        ]
    ).to_csv(path, index=False, encoding="utf-8")


def build_sector_flows(all_frame: pd.DataFrame, registry: SectorRegistry, closes: Dict[str, pd.Series], out: Path) -> Path:
    rows = []
    for day_str, group in all_frame.groupby("date"):
        day = date.fromisoformat(str(day_str))
        flows = [
            InstitutionalFlow(
                date=day,
                symbol=str(r.symbol),
                name=str(r.symbol),
                foreign_net_shares=float(r.foreign_net_shares),
                trust_net_shares=float(r.trust_net_shares),
                dealer_net_shares=float(r.dealer_net_shares),
                total_net_shares=float(r.total_net_shares),
            )
            for r in group.itertuples()
        ]
        close_map = {}
        cutoff = pd.Timestamp(day)
        for symbol, series in closes.items():
            subset = series.loc[:cutoff]
            if not subset.empty:
                close_map[symbol] = float(subset.iloc[-1])
        for sector in registry.all():
            agg = aggregate_sector_flow(sector, flows, closes=close_map)
            rows.append(
                {
                    "date": day.isoformat(),
                    "sector": sector.sector_id,
                    "name": sector.name,
                    "foreign_net_shares": agg.foreign_net_shares,
                    "trust_net_shares": agg.trust_net_shares,
                    "dealer_net_shares": agg.dealer_net_shares,
                    "total_net_shares": agg.total_net_shares,
                    "net_value": agg.net_value,
                    "coverage": f"{agg.coverage}/{agg.members}",
                }
            )
    path = out / "sector_flows.csv"
    pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8")
    return path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2023-01-03")
    parser.add_argument("--end", default="2026-11-13")
    parser.add_argument("--sectors", default="config/sectors.yaml")
    parser.add_argument("--bars-dir", default="data/bars")
    parser.add_argument("--price-dir", default=None, help="FinMind 日線目錄；預設 out/prices")
    parser.add_argument("--out", default="data/finmind")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--max-symbols", type=int, default=None)
    args = parser.parse_args()

    load_dotenv()
    registry = SectorRegistry.load(args.sectors)
    symbols = sorted({m.symbol for s in registry.all() for m in s.members})
    if args.max_symbols:
        symbols = symbols[: args.max_symbols]
    out = Path(args.out)
    inst_dir = out / "institutional"
    inst_dir.mkdir(parents=True, exist_ok=True)
    client = FinMindClient()
    usage_before = client.usage()
    print(f"usage before: {usage_before.user_count}/{usage_before.api_request_limit}")

    downloaded = []
    skipped = []
    failed = []
    try:
        for symbol in symbols:
            path = inst_dir / f"{symbol}.csv"
            if path.exists() and not args.force:
                skipped.append(symbol)
                continue
            try:
                rows = client.fetch_institutional(symbol, date.fromisoformat(args.start), date.fromisoformat(args.end))
                save_symbol(rows, path)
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
        usage_after = client.usage()
        print(f"usage after: {usage_after.user_count}/{usage_after.api_request_limit}")

    frames = []
    for path in sorted(inst_dir.glob("*.csv")):
        frame = pd.read_csv(path)
        frames.append(frame)
    if frames:
        all_frame = pd.concat(frames, ignore_index=True).drop_duplicates(["date", "symbol"], keep="last")
        all_frame.sort_values(["date", "symbol"]).to_csv(out / "all.csv", index=False, encoding="utf-8")
        price_dir = Path(args.price_dir) if args.price_dir else out / "prices"
        if not price_dir.exists():
            price_dir = Path(args.bars_dir)
        closes = load_close_series(registry, price_dir)
        flows_path = build_sector_flows(all_frame, registry, closes, out)
        print(f"wrote {out / 'all.csv'}")
        print(f"wrote {flows_path}")
    print(f"downloaded={len(downloaded)} skipped={len(skipped)} failed={len(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
