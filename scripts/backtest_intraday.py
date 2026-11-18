#!/usr/bin/env python3
"""日內策略回測：ORB / 第一小時濾網突破 / 5分K 3K+MA21。
用法：python scripts/backtest_intraday.py <1min.csv> --mult 200 --tick 1 --fee 200
資料未到位前，用 --synthetic 產生假資料自我測試。
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from tw_futures.research.intraday import apply_slippage, day_session, load_intraday, resample, trade_stats


def orb(df: pd.DataFrame, minutes: int = 30, k: float = 0.5, slippage_ticks: int = 0, tick_size: float = 1.0) -> list[dict]:
    n_bars = max(1, minutes // 5)
    trades = []
    for day, g in df.groupby(df.index.date):
        if len(g) < n_bars + 1:
            continue
        opening = g.iloc[:n_bars]
        or_high = opening["high"].max(); or_low = opening["low"].min()
        rng = or_high - or_low
        if rng <= 0:
            continue
        for _, bar in g.iloc[n_bars:].iterrows():
            if bar["high"] > or_high:
                entry = apply_slippage(or_high, 1, slippage_ticks, tick_size)
                stop = or_low - slippage_ticks * tick_size
                target = entry + k * rng
                exit_px = None
                for _, b2 in g.iloc[g.index.get_loc(bar.name):].iterrows():
                    if b2["low"] <= stop:
                        exit_px = apply_slippage(stop, -1, slippage_ticks, tick_size); break
                    if b2["high"] >= target:
                        exit_px = apply_slippage(target, -1, slippage_ticks, tick_size); break
                exit_px = exit_px if exit_px is not None else g.iloc[-1]["close"]
                trades.append({"day": day, "dir": 1, "entry": entry, "exit": exit_px})
                break
            elif bar["low"] < or_low:
                entry = apply_slippage(or_low, -1, slippage_ticks, tick_size)
                stop = or_high + slippage_ticks * tick_size
                target = entry - k * rng
                exit_px = None
                for _, b2 in g.iloc[g.index.get_loc(bar.name):].iterrows():
                    if b2["high"] >= stop:
                        exit_px = apply_slippage(stop, 1, slippage_ticks, tick_size); break
                    if b2["low"] <= target:
                        exit_px = apply_slippage(target, 1, slippage_ticks, tick_size); break
                exit_px = exit_px if exit_px is not None else g.iloc[-1]["close"]
                trades.append({"day": day, "dir": -1, "entry": entry, "exit": exit_px})
                break
    return trades


def first_hour_breakout(df: pd.DataFrame, minutes: int = 60, slippage_ticks: int = 0, tick_size: float = 1.0) -> list[dict]:
    # 同 ORB，但開盤區間取 60 分鐘
    return orb(df, minutes=minutes, k=0.5, slippage_ticks=slippage_ticks, tick_size=tick_size)


def three_bar_ma(df: pd.DataFrame, ma: int = 21, slippage_ticks: int = 0, tick_size: float = 1.0) -> list[dict]:
    ma_s = df["close"].rolling(ma).mean()
    trades = []
    for day, g in df.groupby(df.index.date):
        g = g.copy(); g["ma"] = g["close"].rolling(ma).mean()
        for i in range(3, len(g)):
            bar = g.iloc[i]
            prev3_high = g["high"].iloc[i - 3:i].max()
            prev3_low = g["low"].iloc[i - 3:i].min()
            if pd.notna(bar["ma"]):
                if bar["close"] > bar["ma"] and bar["high"] > prev3_high:
                    entry = apply_slippage(prev3_high, 1, slippage_ticks, tick_size)
                    stop = g["low"].iloc[i - 1]
                    trades.append({"day": day, "dir": 1, "entry": entry, "exit": g.iloc[-1]["close"]})
                    break
                elif bar["close"] < bar["ma"] and bar["low"] < prev3_low:
                    entry = apply_slippage(prev3_low, -1, slippage_ticks, tick_size)
                    stop = g["high"].iloc[i - 1]
                    trades.append({"day": day, "dir": -1, "entry": entry, "exit": g.iloc[-1]["close"]})
                    break
    return trades


def run(df, strategy, mult, tick, fee_twd, slip):
    trades = strategy(df, slippage_ticks=slip, tick_size=tick)
    total_cost = 0.0
    for t in trades:
        pts = (t["exit"] - t["entry"]) * t["dir"]
        gross = pts * mult
        t["pnl"] = gross - fee_twd  # 每趟固定成本
    return trades


def synthetic(path: Path, days: int = 60) -> None:
    rng = np.random.default_rng(7)
    rows = []
    for d in range(days):
        base = pd.Timestamp("2026-01-05") + pd.Timedelta(days=d)
        t = pd.Timestamp(base).replace(hour=8, minute=45)
        px = 23000 + rng.normal(0, 30)
        for _ in range(60):
            px += rng.normal(0, 6)
            rows.append((t, px, px + rng.uniform(0, 8), px - rng.uniform(0, 8), px, int(rng.uniform(10, 100))))
            t += pd.Timedelta(minutes=5)
    df = pd.DataFrame(rows, columns=["datetime", "open", "high", "low", "close", "volume"])
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("data", nargs="?", help="1min CSV")
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--mult", type=int, default=200)
    ap.add_argument("--tick", type=float, default=1.0)
    ap.add_argument("--fee", type=float, default=200.0)
    ap.add_argument("--resample", default="5min")
    args = ap.parse_args()

    path = Path("data/intraday/synthetic_5min.csv") if args.synthetic else Path(args.data)
    if args.synthetic:
        synthetic(path)
    df = load_intraday(path)
    if args.resample != "1min":
        df = resample(df, args.resample)
    df = day_session(df)
    strategies = {"ORB_30m": orb, "FirstHour_60m": first_hour_breakout, "3Bar_MA21": three_bar_ma}
    for name, s in strategies.items():
        for slip in (0, 1, 2):
            trades = run(df, s, args.mult, args.tick, args.fee, slip)
            st = trade_stats(trades, equity=2_000_000)
            print(f"{name} slip={slip}tick: {st}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
