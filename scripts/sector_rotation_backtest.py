#!/usr/bin/env python3
"""Sector rotation 日線回測（price_volume / institutional / blended）。

目前 T86 只有 20 天，因此 blended 的正式統計結論不足；
此腳本先驗證流程與輸出，不把 20 天結果當成策略績效。
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

from tw_futures.intel.loader import load_daily_frame, load_registry_bars
from tw_futures.research import SectorHeatMonitor, SectorRegistry, SectorRotationPolicy


def load_finmind_frames(registry: SectorRegistry, price_dir: Path) -> Dict[str, pd.DataFrame]:
    frames = {}
    for sector in registry.all():
        for member in sector.members:
            if member.symbol in frames:
                continue
            path = price_dir / f"{member.symbol}.csv"
            if not path.exists():
                continue
            frame = pd.read_csv(path)
            frame["date"] = pd.to_datetime(frame["date"])
            frame = frame.set_index("date").sort_index()
            frames[member.symbol] = frame[["open", "close", "volume"]].astype(float)
    return frames


def load_institutional(path: Path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    frame = pd.read_csv(path)
    frame["date"] = pd.to_datetime(frame["date"])
    return frame.pivot_table(index="date", columns="sector", values="net_value", aggfunc="last")


def metrics(returns: pd.Series, weights: pd.DataFrame, turnover: pd.Series) -> Dict[str, float]:
    returns = returns.dropna()
    if returns.empty:
        return {}
    equity = (1 + returns).cumprod()
    years = len(returns) / 252
    cagr = equity.iloc[-1] ** (1 / years) - 1 if years > 0 and equity.iloc[-1] > 0 else np.nan
    dd = equity / equity.cummax() - 1
    return {
        "days": len(returns),
        "total_return": float(equity.iloc[-1] - 1),
        "cagr": float(cagr),
        "sharpe": float(returns.mean() / returns.std(ddof=1) * np.sqrt(252)) if len(returns) > 1 and returns.std(ddof=1) > 0 else 0.0,
        "max_drawdown": float(dd.min()),
        "exposure": float(weights.abs().sum(axis=1).mean()) if not weights.empty else 0.0,
        "turnover": float(turnover.sum()),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sectors", default="config/sectors.yaml")
    parser.add_argument("--bars-dir", default="data/bars")
    parser.add_argument("--institutional", default="data/twse/sector_flows.csv")
    parser.add_argument("--start", default="2026-10-15")
    parser.add_argument("--end", default="2026-11-13")
    parser.add_argument("--flow-mode", choices=["price_volume", "institutional", "blended"], default="blended")
    parser.add_argument("--lookback", type=int, default=20)
    parser.add_argument("--confirm-days", type=int, default=3)
    parser.add_argument("--cost-bps", type=float, default=5.0)
    parser.add_argument("--ignore-regime", action="store_true")
    parser.add_argument("--output", default="reports/sector_rotation")
    parser.add_argument("--price-source", choices=["bars", "finmind"], default="finmind")
    parser.add_argument("--price-dir", default="data/finmind/prices")
    parser.add_argument("--market-symbol", default="MTX")
    parser.add_argument("--market-price-dir", default=None)
    parser.add_argument("--futures-availability", default=None)
    parser.add_argument("--execution", choices=["close", "next_open"], default="close")
    parser.add_argument("--rebalance-days", type=int, default=5)
    args = parser.parse_args()

    registry = SectorRegistry.load(args.sectors)
    start = date.fromisoformat(args.start)
    end = date.fromisoformat(args.end)
    bars_dir = Path(args.bars_dir)
    availability = {}
    if args.futures_availability:
        av = pd.read_csv(args.futures_availability)
        availability = {
            str(row["symbol"]): date.fromisoformat(str(row["first_date"]))
            for _, row in av.iterrows()
            if pd.notna(row.get("first_date"))
        }

    if args.price_source == "finmind":
        bars = load_finmind_frames(registry, Path(args.price_dir))
    else:
        bars = load_registry_bars(registry, bars_dir, date(2023, 1, 3), end)
    if not bars:
        raise SystemExit("no bars")
    if args.market_price_dir:
        mpath = Path(args.market_price_dir) / f"{args.market_symbol}.csv"
        mframe = pd.read_csv(mpath)
        mframe["date"] = pd.to_datetime(mframe["date"])
        market = mframe.set_index("date")["close"].astype(float)
    else:
        market = load_daily_frame(args.market_symbol, bars_dir, date(2023, 1, 3), end)["close"]
    institutional = load_institutional(Path(args.institutional))
    monitor = SectorHeatMonitor(
        registry,
        bars,
        market=market,
        confirm_days=args.confirm_days,
        institutional=institutional,
        flow_mode=args.flow_mode,
        institutional_lookback=args.lookback,
    )
    policy = SectorRotationPolicy(max_total=3, max_per_sector=1)

    close = pd.DataFrame({s: f["close"] for s, f in bars.items()}).sort_index()
    open_px = pd.DataFrame({s: f["open"] for s, f in bars.items() if "open" in f}).sort_index()
    volume = pd.DataFrame({s: f["volume"] for s, f in bars.items()}).sort_index()
    dates = close.index[(close.index >= pd.Timestamp(start)) & (close.index <= pd.Timestamp(end))]
    returns = close.pct_change(fill_method=None).replace([np.inf, -np.inf], 0.0).fillna(0.0)
    open_to_close = (
        (close / open_px - 1.0).replace([np.inf, -np.inf], 0.0).fillna(0.0)
        if not open_px.empty else returns
    )
    weights = pd.DataFrame(0.0, index=dates, columns=close.columns)
    turnover = pd.Series(0.0, index=dates)
    portfolio = pd.Series(0.0, index=dates)
    trades: List[dict] = []
    current = pd.Series(0.0, index=close.columns)
    regime_series = (market > market.rolling(100).mean()).astype(float)

    entry_pending = False
    for i, day in enumerate(dates):
        if i % max(1, args.rebalance_days) == 0:
            regime = "risk_on" if bool(regime_series.loc[:day].iloc[-1]) else "risk_off"
            if args.ignore_regime:
                regime = "risk_on"
            heats = monitor.compute(day.date())
            selected = policy.select(heats, market_regime=regime)
            if availability:
                selected = [leader for leader in selected if leader.symbol in availability and availability[leader.symbol] <= day.date()]
            target = pd.Series(0.0, index=close.columns)
            if selected:
                for leader in selected:
                    target.loc[leader.symbol] = 1.0 / len(selected)
                trades.append(
                    {
                        "date": day.date().isoformat(),
                        "regime": regime,
                        "leaders": ",".join(l.symbol for l in selected),
                        "sectors": ",".join(l.symbol for l in selected),
                    }
                )
            delta = target - current
            turnover.loc[day] = float(delta.abs().sum())
            current = target
            entry_pending = True
        weights.loc[day] = current
        if i + 1 < len(dates):
            nxt = dates[i + 1]
            if args.execution == "next_open" and entry_pending and not open_px.empty:
                portfolio.loc[nxt] = float((current * open_to_close.loc[nxt]).sum())
            else:
                portfolio.loc[nxt] = float((current * returns.loc[nxt]).sum())
            portfolio.loc[nxt] -= float(turnover.loc[day] * args.cost_bps / 10000.0)
            entry_pending = False

    result = metrics(portfolio, weights, turnover)
    benchmark = returns.loc[dates].mean(axis=1)
    bench_stats = metrics(benchmark, pd.DataFrame(1 / len(close.columns), index=dates, columns=close.columns), pd.Series(0.0, index=dates))
    out = Path(args.output) / f"{start}_{end}_{args.flow_mode}"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([result]).to_csv(out / "metrics.csv", index=False, encoding="utf-8")
    daily = pd.DataFrame(
        {
            "strategy_return": portfolio,
            "benchmark_return": benchmark,
            "strategy_equity": (1 + portfolio.fillna(0)).cumprod(),
            "benchmark_equity": (1 + benchmark.fillna(0)).cumprod(),
        }
    )
    daily.to_csv(out / "daily.csv", encoding="utf-8")
    pd.DataFrame(trades).to_csv(out / "trades.csv", index=False, encoding="utf-8")
    pd.DataFrame([bench_stats]).to_csv(out / "benchmark_metrics.csv", index=False, encoding="utf-8")
    print("strategy:", result)
    print("benchmark:", bench_stats)
    print("trades:")
    for row in trades:
        print(" ", row)
    print("wrote", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
