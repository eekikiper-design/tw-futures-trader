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
    args = parser.parse_args()

    registry = SectorRegistry.load(args.sectors)
    start = date.fromisoformat(args.start)
    end = date.fromisoformat(args.end)
    bars_dir = Path(args.bars_dir)
    bars = load_registry_bars(registry, bars_dir, date(2023, 1, 3), end)
    if not bars:
        raise SystemExit("no bars")
    market = load_daily_frame("MTX", bars_dir, date(2023, 1, 3), end)["close"]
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
    volume = pd.DataFrame({s: f["volume"] for s, f in bars.items()}).sort_index()
    dates = close.index[(close.index >= pd.Timestamp(start)) & (close.index <= pd.Timestamp(end))]
    returns = close.pct_change().fillna(0.0)
    weights = pd.DataFrame(0.0, index=dates, columns=close.columns)
    turnover = pd.Series(0.0, index=dates)
    portfolio = pd.Series(0.0, index=dates)
    trades: List[dict] = []
    current = pd.Series(0.0, index=close.columns)
    regime_series = (market > market.rolling(100).mean()).astype(float)

    for i, day in enumerate(dates):
        regime = "risk_on" if bool(regime_series.loc[:day].iloc[-1]) else "risk_off"
        if args.ignore_regime:
            regime = "risk_on"
        heats = monitor.compute(day.date())
        selected = policy.select(heats, market_regime=regime)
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
        weights.loc[day] = current
        if i + 1 < len(dates):
            nxt = dates[i + 1]
            portfolio.loc[nxt] = float((current * returns.loc[nxt]).sum())
            portfolio.loc[nxt] -= float(turnover.loc[day] * args.cost_bps / 10000.0)

    result = metrics(portfolio, weights, turnover)
    benchmark = returns.loc[dates].mean(axis=1)
    bench_stats = metrics(benchmark, pd.DataFrame(1 / len(close.columns), index=dates, columns=close.columns), pd.Series(0.0, index=dates))
    out = Path(args.output) / f"{start}_{end}_{args.flow_mode}"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([result]).to_csv(out / "metrics.csv", index=False, encoding="utf-8")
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
