#!/usr/bin/env python3
"""比較 risk-based 與 fixed-margin sizing 的回測結果（離線，不碰 Shioaji）。

用法：
    python scripts/sizing_compare.py
    python scripts/sizing_compare.py --start 2024-01-02 --end 2026-11-12
    python scripts/sizing_compare.py --strategies ma_cross,mean_reversion
"""

from __future__ import annotations

import argparse
import copy
import logging
import sys
from datetime import date
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

from tw_futures.broker.paper import PaperBroker
from tw_futures.config import Config
from tw_futures.data.csv_feed import CSVFeed
from tw_futures.engine.backtest import BacktestEngine
from tw_futures.risk.manager import RiskManager
from tw_futures.strategy import create_strategy, list_strategies


DEFAULT_STRATEGIES = [
    "ma_cross",
    "mean_reversion",
    "market_profile_80",
    "pbd_inspired",
    "opening_range_breakout",
    "range_reversal",
    "rsi_kd_macd",
]

METRIC_KEYS = [
    "total_return",
    "max_drawdown",
    "sharpe",
    "trades",
    "win_rate",
    "profit_factor",
    "total_fees",
    "final_equity",
    "max_margin_used",
]


def run_one(
    base_cfg: Config,
    strategy_name: str,
    sizing_mode: str,
    fixed_pct: float,
    start: date,
    end: date,
    symbol: str,
    max_contracts: int,
) -> Dict[str, Any]:
    cfg = copy.deepcopy(base_cfg)
    cfg.symbols = [s for s in cfg.symbols if s.underlying == symbol]
    cfg.execution.bar_interval_min = 5
    cfg.risk.sizing_mode = sizing_mode
    cfg.risk.fixed_margin_pct = fixed_pct
    cfg.risk.max_position_contracts = max_contracts
    row: Dict[str, Any] = {
        "strategy": strategy_name,
        "sizing": sizing_mode if sizing_mode == "risk" else f"fixed_{fixed_pct:.0%}",
        "fixed_margin_pct": None if sizing_mode == "risk" else fixed_pct,
        "symbol": symbol,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "status": "OK",
        "error": "",
    }
    try:
        strategy = create_strategy(strategy_name, {})
        engine = BacktestEngine(
            cfg,
            CSVFeed(cfg.data.csv_dir),
            strategy,
            RiskManager(cfg.risk),
            PaperBroker(cfg.risk.equity, cfg.costs),
        )
        result = engine.run(start, end)
        for key in METRIC_KEYS:
            row[key] = result.metrics.get(key)
    except Exception as exc:
        row["status"] = "ERROR"
        row["error"] = f"{type(exc).__name__}: {exc}"
    return row


def write_outputs(rows: List[Dict[str, Any]], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(rows)
    csv_path = output_dir / "comparison.csv"
    frame.to_csv(csv_path, index=False, encoding="utf-8")

    lines = [
        "# Sizing comparison",
        "",
        f"Rows: {len(frame)}",
        "",
        "| Strategy | Sizing | Return | Max DD | Sharpe | Trades | Win rate | PF | Fees |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        if row["status"] != "OK":
            lines.append(f"| {row['strategy']} | {row['sizing']} | ERROR | | | | | | |")
            continue
        lines.append(
            "| {strategy} | {sizing} | {ret:.2%} | {dd:.2%} | {sharpe:.2f} | {trades} | "
            "{win:.2%} | {pf} | {fees:,.0f} |".format(
                strategy=row["strategy"],
                sizing=row["sizing"],
                ret=float(row.get("total_return") or 0.0),
                dd=float(row.get("max_drawdown") or 0.0),
                sharpe=float(row.get("sharpe") or 0.0),
                trades=int(row.get("trades") or 0),
                win=float(row.get("win_rate") or 0.0),
                pf=row.get("profit_factor"),
                fees=float(row.get("total_fees") or 0.0),
            )
        )
    lines.append("")
    lines.append("> fixed_margin 模式不套用 risk budget；只受固定保證金比例、保證金上限、max_position_contracts 限制。")
    md_path = output_dir / "summary.md"
    md_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {csv_path}")
    print(f"wrote {md_path}")
    print("\n".join(lines))


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare risk vs fixed-margin sizing")
    parser.add_argument("--config", default="config/config.yaml")
    parser.add_argument("--start", default="2024-01-02")
    parser.add_argument("--end", default="2026-11-12")
    parser.add_argument("--symbol", default="2330")
    parser.add_argument("--strategies", default=",".join(DEFAULT_STRATEGIES))
    parser.add_argument("--fixed-pcts", default="0.10,0.20,0.30")
    parser.add_argument("--max-contracts", type=int, default=20)
    parser.add_argument("--output", default="reports/sizing_compare")
    args = parser.parse_args()

    strategies = [s.strip() for s in args.strategies.split(",") if s.strip()]
    unknown = [s for s in strategies if s not in list_strategies()]
    if unknown:
        parser.error(f"unknown strategies: {unknown}")
    pcts = [float(x) for x in args.fixed_pcts.split(",") if x.strip()]
    start = date.fromisoformat(args.start)
    end = date.fromisoformat(args.end)
    logging.getLogger("tw_futures").setLevel(logging.WARNING)
    base_cfg = Config.load(args.config)

    rows: List[Dict[str, Any]] = []
    for strategy_name in strategies:
        rows.append(run_one(base_cfg, strategy_name, "risk", 0.0, start, end, args.symbol, args.max_contracts))
        for pct in pcts:
            rows.append(
                run_one(
                    base_cfg, strategy_name, "fixed_margin", pct, start, end, args.symbol, args.max_contracts
                )
            )

    output_dir = Path(args.output) / f"{start}_{end}_{args.symbol}"
    write_outputs(rows, output_dir)
    return 1 if any(row["status"] != "OK" for row in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
