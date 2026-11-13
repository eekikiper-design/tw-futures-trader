#!/usr/bin/env python3
"""Phase 1：停損模式 × RR 網格（不改進場訊號）。

用法：
    python scripts/phase1_stop_rr.py --strategy ma_cross --interval 5 \
      --start 2023-01-03 --end 2025-12-31 \
      --output reports/phase1_stop_rr/ma_cross_is.csv

    python scripts/phase1_stop_rr.py --strategy pbd_inspired --interval 15 ...
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from tw_futures.broker.paper import PaperBroker
from tw_futures.config import Config
from tw_futures.data.csv_feed import CSVFeed
from tw_futures.engine.backtest import BacktestEngine
from tw_futures.risk.manager import RiskManager
from tw_futures.strategy import STRATEGIES, create_strategy
from tw_futures.strategy.stop_overlay import StopOverlayStrategy


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--strategy", default="ma_cross")
    parser.add_argument("--interval", type=int, default=5)
    parser.add_argument("--symbols", default="2330")
    parser.add_argument("--start", default="2023-01-03")
    parser.add_argument("--end", default="2025-12-31")
    parser.add_argument("--output", default="reports/phase1_stop_rr/grid.csv")
    parser.add_argument("--atr-values", default="1.0,1.5,2.0,2.5,3.0")
    parser.add_argument("--rr-values", default="1.0,1.5,2.0,2.5,3.0")
    parser.add_argument("--swing-bars", default="10,20")
    parser.add_argument("--buffer-atr", type=float, default=0.25)
    parser.add_argument("--min-trades", type=int, default=20)
    return parser.parse_args()


def run_one(strategy_name: str, stop_mode: str, stop_atr: float,
            swing_bars: int, buffer_atr: float, rr, start: date, end: date):
    # Config.load is cheap；避免共用可變狀態
    config = Config.load("config/config.yaml")
    config.symbols = [s for s in config.symbols if s.underlying in SYMBOLS]
    config.execution.bar_interval_min = INTERVAL
    base = create_strategy(strategy_name, STRATEGIES[strategy_name].default_params())
    if stop_mode == "strategy" and rr is None:
        strategy = base
    else:
        strategy = StopOverlayStrategy(
            base,
            stop_mode=stop_mode,
            stop_atr=stop_atr,
            swing_bars=swing_bars,
            buffer_atr=buffer_atr,
            rr=rr,
        )
    engine = BacktestEngine(
        config,
        CSVFeed(config.data.csv_dir),
        strategy,
        RiskManager(config.risk),
        PaperBroker(config.risk.equity, config.costs),
    )
    result = engine.run(start, end)
    m = result.metrics
    trades = result.trades
    n = len(trades)
    stop_n = sum(1 for t in trades if str(t.exit_reason).startswith("stop"))
    wins = [t.net_pnl for t in trades if t.net_pnl > 0]
    losses = [t.net_pnl for t in trades if t.net_pnl < 0]
    avg_win = sum(wins) / len(wins) if wins else 0.0
    avg_loss = sum(losses) / len(losses) if losses else 0.0
    return {
        "strategy": strategy_name,
        "interval": INTERVAL,
        "stop_mode": stop_mode,
        "stop_atr": stop_atr if stop_mode == "atr" else None,
        "swing_bars": swing_bars if stop_mode == "swing" else None,
        "buffer_atr": buffer_atr if stop_mode in ("swing", "va") else None,
        "rr": rr,
        "trades": n,
        "stop_rate": stop_n / n if n else 0.0,
        "win_rate": m["win_rate"],
        "net_pnl": m["final_equity"] - m["initial_equity"],
        "total_return": m["total_return"],
        "expectancy": (m["final_equity"] - m["initial_equity"]) / n if n else 0.0,
        "profit_factor": m["profit_factor"],
        "max_drawdown": m["max_drawdown"],
        "sharpe": m["sharpe"],
        "total_fees": m["total_fees"],
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        "rr_realized": avg_win / abs(avg_loss) if avg_loss < 0 else None,
    }


def main():
    args = parse_args()
    logging.getLogger("tw_futures").setLevel(logging.ERROR)

    global SYMBOLS, INTERVAL
    SYMBOLS = {item.strip() for item in args.symbols.split(",") if item.strip()}
    INTERVAL = args.interval

    start = date.fromisoformat(args.start)
    end = date.fromisoformat(args.end)
    atr_values = [float(v) for v in args.atr_values.split(",")]
    rr_values = [float(v) for v in args.rr_values.split(",")]
    swing_values = [int(v) for v in args.swing_bars.split(",")]

    config = Config.load("config/config.yaml")
    rows = []

    configs = [("strategy", None, None, None)]
    configs += [("atr", value, None, None) for value in atr_values]
    configs += [("swing", None, value, args.buffer_atr) for value in swing_values]
    configs += [("va", None, None, args.buffer_atr)]

    total = len(configs) * len(rr_values)
    index = 0
    for stop_mode, stop_atr, swing_bars, buffer_atr in configs:
        for rr in rr_values:
            index += 1
            print(f"[{index}/{total}] {stop_mode} atr={stop_atr} swing={swing_bars} rr={rr}", flush=True)
            row = run_one(
                args.strategy, stop_mode,
                stop_atr or 2.0, swing_bars or 20, buffer_atr or 0.25,
                rr, start, end,
            )
            rows.append(row)

    frame = pd.DataFrame(rows)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(output, index=False)
    print(f"\n已寫入 {output}")

    eligible = frame[frame["trades"] >= args.min_trades].copy()
    if eligible.empty:
        eligible = frame
    print("\nTop by expectancy（trades >= %d）" % args.min_trades)
    cols = ["stop_mode", "stop_atr", "swing_bars", "rr", "trades", "stop_rate",
            "win_rate", "expectancy", "total_return", "max_drawdown", "profit_factor"]
    print(eligible.sort_values("expectancy", ascending=False)[cols].head(15).to_string(index=False))


if __name__ == "__main__":
    main()
