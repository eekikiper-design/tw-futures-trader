#!/usr/bin/env python3
"""日線 cross-sectional momentum 的穩健性檢查：參數網格 + 隨機選股。"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

import daily_research as dr


def random_ls_target(columns, rng):
    def target(history: pd.DataFrame, mtx: pd.Series) -> pd.Series:
        weights = pd.Series(0.0, index=columns)
        if len(history) < 60:
            return weights
        picks = rng.choice(list(columns), size=4, replace=False)
        weights.loc[picks[:2]] = 0.25
        weights.loc[picks[2:]] = -0.25
        return weights

    return target


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bars-dir", default="data/bars")
    parser.add_argument("--start", default="2023-01-03")
    parser.add_argument("--end", default="2026-11-12")
    parser.add_argument("--universe", default=",".join(dr.DEFAULT_UNIVERSE))
    parser.add_argument("--cost-bps", type=float, default=5.0)
    parser.add_argument("--random-runs", type=int, default=300)
    parser.add_argument("--output", default="reports/daily_robustness")
    args = parser.parse_args()

    symbols = [s.strip() for s in args.universe.split(",") if s.strip()]
    start = date.fromisoformat(args.start)
    end = date.fromisoformat(args.end)
    bars_dir = Path(args.bars_dir)
    close = dr.load_panel(bars_dir, symbols, start, end)
    mtx = dr.load_daily("MTX", bars_dir, start, end).reindex(close.index).ffill()

    grid: List[Dict[str, float]] = []
    for lookback in (20, 60, 120):
        for top_n in (1, 2):
            port, weights, turnover, rebalances = dr.run_weights(
                close,
                mtx,
                lambda h, m, lb=lookback, tn=top_n: dr.xs_long_short(h, m, lb, tn),
                rebalance_every=5,
                cost_bps=args.cost_bps,
                warmup=200,
                allow_short=True,
            )
            result = dr.stats(port, weights, turnover)
            result.update({"lookback": lookback, "top_n": top_n, "rebalances": rebalances})
            grid.append(result)
            print(f"LS lookback={lookback} top_n={top_n}: CAGR={result['cagr']:.2%} Sharpe={result['sharpe']:.2f}")

    rng = np.random.default_rng(42)
    random_stats = []
    for _ in range(args.random_runs):
        port, weights, turnover, _ = dr.run_weights(
            close,
            mtx,
            random_ls_target(close.columns, rng),
            rebalance_every=5,
            cost_bps=args.cost_bps,
            warmup=200,
            allow_short=True,
        )
        result = dr.stats(port, weights, turnover)
        random_stats.append({"cagr": result["cagr"], "sharpe": result["sharpe"]})
    random_frame = pd.DataFrame(random_stats)
    actual = next(row for row in grid if row["lookback"] == 60 and row["top_n"] == 2)
    actual_cagr = float(actual["cagr"])
    actual_sharpe = float(actual["sharpe"])
    summary = {
        "actual_60d_top2": {"cagr": actual_cagr, "sharpe": actual_sharpe},
        "random": {
            "cagr_mean": float(random_frame.cagr.mean()),
            "cagr_p95": float(random_frame.cagr.quantile(0.95)),
            "sharpe_mean": float(random_frame.sharpe.mean()),
            "sharpe_p95": float(random_frame.sharpe.quantile(0.95)),
            "actual_cagr_percentile": float((random_frame.cagr < actual_cagr).mean()),
            "actual_sharpe_percentile": float((random_frame.sharpe < actual_sharpe).mean()),
        },
        "grid": grid,
    }

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    (output / "robustness.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# Daily cross-sectional robustness",
        "",
        f"Period: {start} ~ {end} | cost={args.cost_bps} bps | random runs={args.random_runs}",
        "",
        "| Lookback | Top N | CAGR | Sharpe | Max DD |",
        "|---:|---:|---:|---:|---:|",
    ]
    for row in grid:
        lines.append(
            f"| {row['lookback']} | {row['top_n']} | {row['cagr']:.2%} | "
            f"{row['sharpe']:.2f} | {row['max_drawdown']:.2%} |"
        )
    lines += [
        "",
        "## Random long-short benchmark",
        "",
        f"- actual 60d/top2 CAGR: {actual_cagr:.2%} (percentile {(random_frame.cagr < actual_cagr).mean():.0%})",
        f"- random CAGR mean: {random_frame.cagr.mean():.2%}, p95: {random_frame.cagr.quantile(0.95):.2%}",
        f"- actual Sharpe: {actual_sharpe:.2f} (percentile {(random_frame.sharpe < actual_sharpe).mean():.0%})",
        f"- random Sharpe mean: {random_frame.sharpe.mean():.2f}, p95: {random_frame.sharpe.quantile(0.95):.2f}",
    ]
    (output / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
