#!/usr/bin/env python3
"""Sector rotation per-position stop overlay（12% stop / trailing）。

以 sector_rotation_backtest.py 的 rebalance 日期與 leaders 為目標，
用 FinMind 日線模擬逐檔停損；不修改原始回測。
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

from tw_futures.research import SectorRegistry


def load_prices(price_dir: Path, symbols: List[str]) -> Dict[str, pd.DataFrame]:
    out = {}
    for symbol in symbols:
        path = price_dir / f"{symbol}.csv"
        if not path.exists():
            continue
        frame = pd.read_csv(path)
        if frame.empty:
            continue
        frame = frame.rename(columns={"max": "high", "min": "low", "Trading_Volume": "volume"})
        frame["date"] = pd.to_datetime(frame["date"])
        frame = frame.set_index("date").sort_index()
        cols = ["open", "high", "low", "close"]
        if "volume" in frame.columns:
            cols.append("volume")
        else:
            frame["volume"] = 0.0
            cols.append("volume")
        out[symbol] = frame[cols].astype(float)
    return out


def metrics(returns: pd.Series) -> dict:
    returns = returns.dropna()
    eq = (1 + returns).cumprod()
    years = len(returns) / 252
    cagr = eq.iloc[-1] ** (1 / years) - 1 if years > 0 and eq.iloc[-1] > 0 else np.nan
    dd = eq / eq.cummax() - 1
    return {
        "days": len(returns),
        "total_return": float(eq.iloc[-1] - 1),
        "cagr": float(cagr),
        "sharpe": float(returns.mean() / returns.std(ddof=1) * np.sqrt(252)) if len(returns) > 1 and returns.std(ddof=1) > 0 else 0.0,
        "max_drawdown": float(dd.min()),
    }


def simulate(
    prices: Dict[str, pd.DataFrame],
    dates: pd.DatetimeIndex,
    rebalance_dates: set,
    targets: Dict[str, List[str]],
    stop_loss: float,
    trailing: float,
    cost_bps: float,
    max_hold_days: int = 0,
    exposures: Dict[str, float] | None = None,
) -> tuple[pd.Series, list]:
    result = pd.Series(0.0, index=dates)
    trades = []
    # periods: signal at rebalance close -> entry next open -> end at next rebalance close
    for i, day in enumerate(dates[:-1]):
        if day not in rebalance_dates:
            continue
        nxt = dates[i + 1]
        symbols = targets.get(day.strftime("%Y-%m-%d"), [])
        if not symbols:
            continue
        n = len(symbols)
        exposure = float((exposures or {}).get(day.strftime("%Y-%m-%d"), 1.0))
        period_dates = dates[(dates > day) & (dates <= (dates[dates.get_loc(day) + 1] if False else dates[-1]))]
        # find next rebalance date after day
        future = [d for d in dates[dates.get_loc(day) + 1:] if d in rebalance_dates]
        end = future[0] if future else dates[-1]
        period = dates[(dates > day) & (dates <= end)]
        if period.empty:
            continue
        use_stops = stop_loss > 0 or trailing > 0
        active = {}
        for symbol in symbols:
            frame = prices.get(symbol)
            if frame is None or nxt not in frame.index:
                continue
            entry = float(frame.loc[nxt, "open"])
            if entry <= 0:
                continue
            active[symbol] = {"entry": entry, "peak": entry, "prev": entry, "active": True, "stopped": False, "stop": entry * (1 - stop_loss), "held": 0}
        if not active:
            continue
        # cost: entry + eventual exit (approx 2x one-way) only once per period
        result.loc[period[0]] -= cost_bps / 10000.0 * 2 * exposure
        for d in period:
            daily = 0.0
            for symbol, pos in active.items():
                frame = prices[symbol]
                if d not in frame.index or not pos["active"]:
                    continue
                row = frame.loc[d]
                high = float(row["high"]); low = float(row["low"]); close = float(row["close"]); openp = float(row["open"])
                if min(high, low, close, openp, pos["prev"]) <= 0:
                    continue
                pos["held"] += 1
                pos["peak"] = max(pos["peak"], high)
                stop = None
                if use_stops:
                    stop = pos["entry"] * (1 - stop_loss) if stop_loss > 0 else 0.0
                    if trailing > 0:
                        stop = max(stop, pos["peak"] * (1 - trailing))
                pos["stop"] = stop
                if stop is not None and low <= stop:
                    exit_price = openp if openp < stop else stop
                    daily += (exit_price / pos["prev"] - 1.0) / n
                    pos["active"] = False
                    pos["stopped"] = True
                    trades.append({"date": d.date().isoformat(), "symbol": symbol, "reason": "stop", "price": exit_price})
                else:
                    if max_hold_days > 0 and pos["held"] >= max_hold_days:
                        daily += (close / pos["prev"] - 1.0) / n
                        pos["active"] = False
                        pos["stopped"] = True
                        trades.append({"date": d.date().isoformat(), "symbol": symbol, "reason": "max_hold", "price": close})
                    else:
                        daily += (close / pos["prev"] - 1.0) / n
                        pos["prev"] = close
            result.loc[d] += daily * exposure
    return result, trades


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--daily", default="reports/sector_rotation/weekly_next_open/2023-01-03_2026-11-13_blended/daily.csv")
    parser.add_argument("--trades", default="reports/sector_rotation/weekly_next_open/2023-01-03_2026-11-13_blended/trades.csv")
    parser.add_argument("--price-dir", default="data/finmind/prices")
    parser.add_argument("--sectors", default="config/sectors.yaml")
    parser.add_argument("--rebalance-days", type=int, default=5)
    parser.add_argument("--stop-loss", type=float, default=0.12)
    parser.add_argument("--trailing", type=float, default=0.12)
    parser.add_argument("--cost-bps", type=float, default=5.0)
    parser.add_argument("--max-hold-days", type=int, default=0)
    parser.add_argument("--output", default="reports/sector_rotation/stops_12pct")
    args = parser.parse_args()

    daily = pd.read_csv(args.daily, index_col=0, parse_dates=True)
    trade_frame = pd.read_csv(args.trades)
    targets = {
        str(row["date"]): str(row["leaders"]).split(",")
        for _, row in trade_frame.iterrows()
        if str(row["leaders"]).strip()
    }
    dates = daily.index
    rebalance_dates = set(dates[:: max(1, args.rebalance_days)][:-1])
    registry = SectorRegistry.load(args.sectors)
    symbols = sorted({m.symbol for s in registry.all() for m in s.members})
    prices = load_prices(Path(args.price_dir), symbols)

    stopped_returns, trades = simulate(
        prices, dates, rebalance_dates, targets, args.stop_loss, args.trailing, args.cost_bps, args.max_hold_days
    )
    # baseline: no stops, same period targets and entry/cost
    base_returns, _ = simulate(prices, dates, rebalance_dates, targets, 0.0, 0.0, args.cost_bps, 0)
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    baseline_metrics = {"version": "baseline", **metrics(base_returns)}
    stopped_metrics = {"version": "stopped", **metrics(stopped_returns)}
    pd.DataFrame([baseline_metrics, stopped_metrics]).to_csv(out / "metrics.csv", index=False, encoding="utf-8")
    daily_out = pd.DataFrame(
        {
            "baseline_return": base_returns,
            "stopped_return": stopped_returns,
            "baseline_equity": (1 + base_returns).cumprod(),
            "stopped_equity": (1 + stopped_returns).cumprod(),
            "benchmark_return": daily["benchmark_return"],
            "benchmark_equity": (1 + daily["benchmark_return"]).cumprod(),
        }
    )
    daily_out.to_csv(out / "daily.csv", encoding="utf-8")
    pd.DataFrame(trades).to_csv(out / "stops.csv", index=False, encoding="utf-8")
    print("baseline", metrics(base_returns))
    print("stopped ", metrics(stopped_returns))
    print("stops", len(trades))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
