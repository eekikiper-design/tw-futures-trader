#!/usr/bin/env python3
"""以股票期貨候選池 + 20 日成交金額排名，建立近似 as-of 龍頭。"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd
import yaml

from tw_futures.research import SectorRegistry


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--universe", default="data/asof/universe.csv")
    parser.add_argument("--price-dir", default="data/asof/prices")
    parser.add_argument("--calendar", default="data/finmind/market/TAIEX.csv")
    parser.add_argument("--sectors", default="config/sectors.yaml")
    parser.add_argument("--out", default="data/asof")
    parser.add_argument("--leaders-per-sector", type=int, default=3)
    parser.add_argument("--step", type=int, default=20)
    parser.add_argument("--out-name", default="asof_leaders.csv")
    parser.add_argument("--start", default="2015-01-05")
    parser.add_argument("--end", default="2022-12-30")
    parser.add_argument("--liquidity", default=None)
    parser.add_argument("--min-volume", type=float, default=100.0)
    parser.add_argument("--min-oi", type=float, default=100.0)
    args = parser.parse_args()

    universe = pd.read_csv(args.universe)
    calendar = pd.read_csv(args.calendar, parse_dates=["date"])["date"].sort_values()
    calendar = calendar[(calendar >= args.start) & (calendar <= args.end)]
    rebalance_dates = calendar.iloc[:: args.step]

    rows = []
    for _, item in universe.iterrows():
        path = Path(args.price_dir) / f"{item.symbol}.csv"
        if not path.exists():
            continue
        try:
            frame = pd.read_csv(path)
        except Exception:
            continue
        if frame.empty:
            continue
        frame["date"] = pd.to_datetime(frame["date"])
        frame = frame.sort_values("date")
        if "Trading_money" in frame.columns:
            frame["turnover"] = pd.to_numeric(frame["Trading_money"], errors="coerce")
        elif "volume" in frame.columns:
            frame["turnover"] = pd.to_numeric(frame["close"], errors="coerce") * pd.to_numeric(frame["volume"], errors="coerce")
        else:
            continue
        frame["close"] = pd.to_numeric(frame["close"], errors="coerce")
        frame["turnover_20d"] = frame["turnover"].rolling(20, min_periods=15).mean()
        frame["ret20"] = frame["close"] / frame["close"].shift(19) - 1
        frame["sma20"] = frame["close"].rolling(20, min_periods=15).mean()
        subset = frame[frame["date"].isin(rebalance_dates)]
        for _, r in subset.iterrows():
            if pd.isna(r.turnover_20d) or pd.isna(r.ret20):
                continue
            rows.append({
                "date": r.date.date().isoformat(),
                "sector": item.sector,
                "symbol": item.symbol,
                "name": item["name"],
                "turnover_20d": float(r.turnover_20d),
                "ret20": float(r.ret20),
                "above_sma20": bool(r.close > r.sma20),
            })
    long = pd.DataFrame(rows)
    if long.empty:
        raise SystemExit("no as-of rows")
    if args.liquidity:
        liq = pd.read_csv(args.liquidity)
        liq = liq[(liq.avg_volume_20d >= args.min_volume) & (liq.avg_oi_20d >= args.min_oi)]
        eligible = set(zip(liq.date.astype(str), liq.symbol.astype(str)))
        before = len(long)
        long = long[long.apply(lambda r: (str(r.date), str(r.symbol)) in eligible, axis=1)]
        print("liquidity filter", before, "->", len(long))
    leaders = (
        long.sort_values(["date", "sector", "turnover_20d"], ascending=[True, True, False])
        .groupby(["date", "sector"], as_index=False)
        .head(args.leaders_per_sector)
    )
    leaders["rank"] = leaders.groupby(["date", "sector"])["turnover_20d"].rank(ascending=False, method="first").astype(int)
    out = Path(args.out)
    leaders.to_csv(out / args.out_name, index=False, encoding="utf-8")

    # compare with current registry leaders
    registry = SectorRegistry.load(args.sectors)
    current = {s.sector_id: [m.symbol for m in s.members if m.symbol in {x.symbol for x in s.members}] for s in registry.all()}
    fixed = {s.sector_id: list(dict.fromkeys(s.leaders)) if hasattr(s, "leaders") else [] for s in []}
    # registry doesn't expose leaders directly; read yaml
    raw = yaml.safe_load(Path(args.sectors).read_text(encoding="utf-8"))["sectors"]
    fixed = {sid: [str(x) for x in sec.get("leaders", [])] for sid, sec in raw.items()}
    comp = []
    for date, group in leaders.groupby("date"):
        for sector, sec in group.groupby("sector"):
            asof = {str(x) for x in sec.symbol}
            base = {str(x) for x in fixed.get(sector, [])}
            comp.append({"date": date, "sector": sector, "overlap": len(asof & base), "asof": ",".join(sorted(asof)), "fixed": ",".join(sorted(base))})
    comp_df = pd.DataFrame(comp)
    comp_df.to_csv(out / "asof_overlap.csv", index=False, encoding="utf-8")
    comp_df["year"] = comp_df.date.str[:4]
    print(comp_df.groupby("year")["overlap"].mean().round(2).to_string())
    print("overall overlap", round(comp_df.overlap.mean(), 3))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
