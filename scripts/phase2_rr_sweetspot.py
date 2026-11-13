#!/usr/bin/env python3
"""Phase 2：進場訊號 × 停損寬度 × RR 的甜蜜點分析。

同一批進場訊號，不改進場，只改變：
- 停損寬度 k × ATR
- RR（停利 = 停損 × RR）

用 1 分 K 路徑判斷「停損先到還是停利先到」，計算扣成本後的 R 期望值。
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from tw_futures.config import Config
from tw_futures.constants import TAIPEI
from tw_futures.contracts import ContractSpec
from tw_futures.data.base import resample_bars
from tw_futures.models import Bar
from tw_futures.strategy import STRATEGIES, create_strategy
from tw_futures.strategy.indicators import ATR

RR_VALUES = [0.25, 0.33, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0]
STOP_KS = [1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0]
SESSION_END_MINUTES = 13 * 60 + 30


def load_minute(symbol: str) -> pd.DataFrame:
    frame = pd.read_csv(Path("data/bars") / f"{symbol}.csv")
    frame["ts"] = pd.to_datetime(frame["ts"], utc=True).dt.tz_convert(TAIPEI)
    frame = frame.set_index("ts").sort_index()
    minutes = frame.index.hour * 60 + frame.index.minute
    frame = frame[(minutes >= 8 * 60 + 45) & (minutes <= SESSION_END_MINUTES)]
    return frame


def to_bars(frame: pd.DataFrame, symbol: str) -> list[Bar]:
    return [
        Bar(symbol, ts, row["open"], row["high"], row["low"], row["close"], row["volume"])
        for ts, row in frame.iterrows()
    ]


def collect_entries(
    minute: pd.DataFrame,
    symbol: str,
    strategy_name: str,
    interval: int,
    params: dict,
) -> list[dict]:
    frame = resample_bars(minute, interval)
    bars = to_bars(frame, symbol)
    strategy = create_strategy(strategy_name, params)
    atr = ATR(14)
    entries: list[dict] = []
    for index, bar in enumerate(bars):
        signal = strategy.on_bar(bar, None)
        atr_value = atr.update(bar.high, bar.low, bar.close)
        if signal is None or signal.action not in ("buy", "sell"):
            continue
        if index + 1 >= len(bars):
            continue
        next_bar = bars[index + 1]
        if next_bar.ts.date() != bar.ts.date():
            continue
        if atr_value is None or atr_value <= 0:
            continue
        entries.append(
            {
                "signal_ts": bar.ts,
                "entry_ts": next_bar.ts,
                "side": signal.action,
                "entry_price": float(next_bar.open),
                "atr": float(atr_value),
            }
        )
    return entries


def simulate(
    entry: dict,
    path: pd.DataFrame,
    stop_distance: float,
    rr: float,
    multiplier: float,
    tick: float,
    fee_per_contract: float,
    tax_rate: float,
    slippage_ticks: int,
) -> dict:
    side = entry["side"]
    entry_price = entry["entry_price"]
    direction = 1 if side == "buy" else -1
    stop = entry_price - direction * stop_distance
    target = entry_price + direction * stop_distance * rr

    exit_price = float(path.iloc[-1]["close"])
    reason = "time"
    for _, bar in path.iterrows():
        open_ = float(bar["open"])
        high = float(bar["high"])
        low = float(bar["low"])
        if side == "buy":
            if open_ <= stop:
                exit_price, reason = open_, "stop_gap"
                break
            if open_ >= target:
                exit_price, reason = open_, "target_gap"
                break
            if low <= stop:
                exit_price, reason = stop, "stop"
                break
            if high >= target:
                exit_price, reason = target, "target"
                break
        else:
            if open_ >= stop:
                exit_price, reason = open_, "stop_gap"
                break
            if open_ <= target:
                exit_price, reason = open_, "target_gap"
                break
            if high >= stop:
                exit_price, reason = stop, "stop"
                break
            if low <= target:
                exit_price, reason = target, "target"
                break

    gross_points = (exit_price - entry_price) * direction
    gross_r = gross_points / stop_distance
    # 成本（點數）
    fees = 2 * fee_per_contract / multiplier
    tax = tax_rate * (entry_price + exit_price)
    slippage = 2 * slippage_ticks * tick
    cost_points = fees + tax + slippage
    net_r = gross_r - cost_points / stop_distance
    return {
        "gross_r": gross_r,
        "net_r": net_r,
        "win": 1 if reason.startswith("target") else 0,
        "reason": reason,
        "exit_price": exit_price,
        "cost_points": cost_points,
    }


def run_grid(entries: list[dict], minute: pd.DataFrame, spec: ContractSpec, costs) -> pd.DataFrame:
    rows = []
    for entry in entries:
        day = entry["entry_ts"].date()
        path = minute[(minute.index.date == day) & (minute.index >= entry["entry_ts"])]
        if path.empty:
            continue
        for stop_k in STOP_KS:
            stop_distance = entry["atr"] * stop_k
            if stop_distance <= 0:
                continue
            for rr in RR_VALUES:
                result = simulate(
                    entry,
                    path,
                    stop_distance=stop_distance,
                    rr=rr,
                    multiplier=spec.multiplier,
                    tick=spec.tick_for(entry["entry_price"]),
                    fee_per_contract=costs.fee_per_contract,
                    tax_rate=costs.tax_rate,
                    slippage_ticks=costs.slippage_ticks,
                )
                rows.append(
                    {
                        "signal_ts": entry["signal_ts"],
                        "entry_ts": entry["entry_ts"],
                        "side": entry["side"],
                        "stop_k": stop_k,
                        "rr": rr,
                        "stop_distance": stop_distance,
                        "reason": result["reason"],
                        "win": result["win"],
                        "gross_r": result["gross_r"],
                        "net_r": result["net_r"],
                        "cost_points": result["cost_points"],
                    }
                )
    return pd.DataFrame(rows)


def summarize(frame: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (stop_k, rr), group in frame.groupby(["stop_k", "rr"]):
        net = group["net_r"]
        wins = group["win"]
        positives = net[net > 0]
        negatives = net[net < 0]
        pf = positives.sum() / abs(negatives.sum()) if negatives.sum() < 0 else np.nan
        rows.append(
            {
                "stop_k": stop_k,
                "rr": rr,
                "trades": len(group),
                "win_rate": wins.mean(),
                "break_even_win_rate": 1 / (1 + rr),
                "expectancy_r": net.mean(),
                "total_r": net.sum(),
                "profit_factor": pf,
                "stop_rate": group["reason"].str.startswith("stop").mean(),
                "time_rate": (group["reason"] == "time").mean(),
            }
        )
    return pd.DataFrame(rows).sort_values(["stop_k", "rr"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--symbol", default="2330")
    parser.add_argument("--output-dir", default="reports/phase2_rr")
    args = parser.parse_args()
    logging.getLogger("tw_futures").setLevel(logging.ERROR)

    config = Config.load("config/config.yaml")
    spec = ContractSpec.from_symbol_config(
        next(s for s in config.symbols if s.underlying == args.symbol)
    )
    minute = load_minute(args.symbol)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    specs = [
        ("ma_cross", 5, STRATEGIES["ma_cross"].default_params()),
        ("pbd_inspired", 15, STRATEGIES["pbd_inspired"].default_params()),
        ("market_profile_80", 5, STRATEGIES["market_profile_80"].default_params()),
    ]

    summary_all = []
    for name, interval, params in specs:
        print(f"收集 {name} 進場訊號...", flush=True)
        entries = collect_entries(minute, args.symbol, name, interval, params)
        print(f"  {len(entries)} 筆進場訊號", flush=True)
        if not entries:
            continue
        grid = run_grid(entries, minute, spec, config.costs)
        grid.to_csv(output_dir / f"{name}_trades.csv", index=False)
        summary = summarize(grid)
        summary.insert(0, "strategy", name)
        summary.to_csv(output_dir / f"{name}_summary.csv", index=False)
        summary_all.append(summary)

        print(f"\n{name}：最佳期望值（trades >= 20）")
        eligible = summary[summary["trades"] >= 20]
        if eligible.empty:
            eligible = summary
        print(
            eligible.sort_values("expectancy_r", ascending=False)
            .head(8)[["stop_k", "rr", "trades", "win_rate", "expectancy_r", "profit_factor", "stop_rate"]]
            .to_string(index=False)
        )
        best = eligible.sort_values("expectancy_r", ascending=False).iloc[0]
        print(
            f"  → 甜蜜點：stop_k={best['stop_k']}, RR={best['rr']}, "
            f"勝率={best['win_rate']:.1%}, 期望={best['expectancy_r']:+.3f}R"
        )

    if summary_all:
        all_summary = pd.concat(summary_all, ignore_index=True)
        all_summary.to_csv(output_dir / "all_summary.csv", index=False)
        print(f"\n已輸出 {output_dir}")


if __name__ == "__main__":
    main()
