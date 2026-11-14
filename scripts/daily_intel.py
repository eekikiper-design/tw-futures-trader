#!/usr/bin/env python3
"""每日 intel 決策包（Phase 1，不含新聞、不下單）。"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, time
from pathlib import Path

import pandas as pd

from tw_futures.constants import TAIPEI
from tw_futures.intel import DecisionPacketBuilder, write_packet
from tw_futures.intel.loader import load_daily_frame, load_registry_bars
from tw_futures.research import SectorHeatMonitor, SectorRegistry, SectorRotationPolicy


def market_regime(market: pd.Series | None) -> str:
    if market is None or len(market) < 100:
        return "unknown"
    return "risk_on" if market.iloc[-1] > market.tail(100).mean() else "risk_off"


def render_markdown(packet: dict) -> str:
    lines = [
        f"# Daily Intel — {packet['as_of']}",
        "",
        f"- data_cutoff: {packet['data_cutoff']}",
        f"- expires_at: {packet['expires_at']}",
        f"- market_regime: {packet['market_regime']}",
        f"- news_available: {packet['news_available']}",
        "",
        "## Sectors",
        "",
        "| Sector | Status | Score | Ret20 | Breadth | Coverage | Confirm |",
        "|---|---|---:|---:|---:|---:|---|",
    ]
    for sector in packet["sectors"]:
        ret20 = "—" if sector["ret20"] is None else f"{sector['ret20']:.2%}"
        breadth = "—" if sector["breadth"] is None else f"{sector['breadth']:.0%}"
        lines.append(
            f"| {sector['name']} | {sector['status']} | {sector['score']:.3f} | "
            f"{ret20} | {breadth} | {sector['coverage']} | {sector['confirmed_inflow']} |"
        )
    lines += ["", "## Candidates", ""]
    if not packet["candidates"]:
        lines.append("_None._")
    else:
        lines += ["| Symbol | Sector | Score | Reason | Invalidation |", "|---|---|---:|---|---|"]
        for c in packet["candidates"]:
            lines.append(
                f"| {c['symbol']} | {c['sector']} | {c['score']:.3f} | {c['reason']} | {c['invalidation']} |"
            )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sectors", default="config/sectors.yaml")
    parser.add_argument("--bars-dir", default="data/bars")
    parser.add_argument("--start", default="2023-01-03")
    parser.add_argument("--end", default="2026-11-12")
    parser.add_argument("--as-of", default=None)
    parser.add_argument("--confirm-days", type=int, default=3)
    parser.add_argument("--flow-mode", choices=["price_volume", "institutional", "blended"], default="blended")
    parser.add_argument("--institutional-file", default="data/twse/sector_flows.csv")
    parser.add_argument("--institutional-lookback", type=int, default=20)
    parser.add_argument("--write", action="store_true", help="寫入 data/intel/")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    registry = SectorRegistry.load(args.sectors)
    start = date.fromisoformat(args.start)
    end = date.fromisoformat(args.end)
    as_of = date.fromisoformat(args.as_of) if args.as_of else end
    bars_dir = Path(args.bars_dir)
    bars = load_registry_bars(registry, bars_dir, start, end)
    try:
        market = load_daily_frame("MTX", bars_dir, start, end)["close"]
        market = market.loc[: pd.Timestamp(as_of)]
    except (FileNotFoundError, KeyError):
        market = None

    institutional = None
    inst_path = Path(args.institutional_file)
    if inst_path.exists():
        try:
            inst_frame = pd.read_csv(inst_path)
            inst_frame["date"] = pd.to_datetime(inst_frame["date"])
            institutional = inst_frame.pivot_table(
                index="date", columns="sector", values="net_value", aggfunc="last"
            )
        except Exception as exc:
            print(f"WARN institutional file ignored: {exc}")
    monitor = SectorHeatMonitor(
        registry,
        bars,
        market=market,
        confirm_days=args.confirm_days,
        institutional=institutional,
        flow_mode=args.flow_mode,
        institutional_lookback=args.institutional_lookback,
    )
    heats = monitor.compute(as_of)
    regime = market_regime(market)
    selected = SectorRotationPolicy(max_total=3, max_per_sector=1).select(
        heats, market_regime=regime
    )
    risk = {
        "max_total_positions": 3,
        "max_per_sector": 1,
        "confirm_days": args.confirm_days,
        "sizing_mode": "risk",
        "max_hold_days": 10,
        "flow_mode": args.flow_mode,
    }
    packet = DecisionPacketBuilder(market_regime=regime).build(
        as_of=as_of,
        heats=heats,
        selected=selected,
        risk=risk,
        data_cutoff=datetime.combine(as_of, time(8, 30), tzinfo=TAIPEI),
    )

    if args.json:
        print(json.dumps(packet, ensure_ascii=False, indent=2))
    else:
        print(render_markdown(packet))
    if args.write:
        out_dir = Path("data/intel")
        json_path = write_packet(packet, out_dir / f"{as_of.isoformat()}.json")
        md_path = out_dir / f"{as_of.isoformat()}.md"
        md_path.write_text(render_markdown(packet), encoding="utf-8")
        print(f"wrote {json_path}")
        print(f"wrote {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
