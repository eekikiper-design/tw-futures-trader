#!/usr/bin/env python3
"""Sector rotation walk-forward / OOS。

Train 選參數（Sharpe），test 只看 OOS；不使用測試期選參數。
"""

from __future__ import annotations

import argparse
import itertools
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

REBALANCE = [5, 10, 20]
CONFIRM = [2, 3, 5]
FOLDS = [
    ("2023-01-03", "2023-12-31", "2024-01-02", "2024-12-31"),
    ("2023-01-03", "2024-12-31", "2025-01-02", "2025-12-31"),
    ("2023-01-03", "2025-12-31", "2026-01-02", "2026-11-13"),
]


def run_one(
    root: Path,
    start: str,
    end: str,
    rebalance: int,
    confirm: int,
    tag: str,
    reuse: bool = False,
    price_dir: str = "data/finmind/prices",
    institutional: str = "data/finmind/sector_flows.csv",
    market_symbol: str = "MTX",
    market_price_dir: str | None = None,
) -> dict:
    out = root / tag
    run_dir = out / f"{start}_{end}_blended"
    if reuse and (run_dir / "metrics.csv").exists():
        metrics = pd.read_csv(run_dir / "metrics.csv").iloc[0].to_dict()
        daily = pd.read_csv(run_dir / "daily.csv", index_col=0, parse_dates=True)
        return {"metrics": metrics, "daily": daily, "dir": run_dir}
    cmd = [
        sys.executable,
        "scripts/sector_rotation_backtest.py",
        "--price-source", "finmind",
        "--execution", "next_open",
        "--rebalance-days", str(rebalance),
        "--confirm-days", str(confirm),
        "--start", start,
        "--end", end,
        "--institutional", institutional,
        "--price-dir", price_dir,
        "--market-symbol", market_symbol,
        *(["--market-price-dir", market_price_dir] if market_price_dir else []),
        "--output", str(out),
        "--cost-bps", "5",
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    run_dir = next(out.glob(f"{start}_{end}_blended"))
    metrics = pd.read_csv(run_dir / "metrics.csv").iloc[0].to_dict()
    daily = pd.read_csv(run_dir / "daily.csv", index_col=0, parse_dates=True)
    return {"metrics": metrics, "daily": daily, "dir": run_dir}


def apply_stops(run_dir: Path, rebalance: int, tag: str, root: Path, reuse: bool = False) -> dict:
    out = root / f"{tag}_stops"
    if reuse and (out / "metrics.csv").exists():
        metrics = pd.read_csv(out / "metrics.csv")
        stopped = metrics[metrics["version"] == "stopped"].iloc[0].to_dict()
        daily = pd.read_csv(out / "daily.csv", index_col=0, parse_dates=True)
        return {"metrics": stopped, "daily": daily, "dir": out}
    cmd = [
        sys.executable,
        "scripts/sector_stops.py",
        "--daily", str(run_dir / "daily.csv"),
        "--trades", str(run_dir / "trades.csv"),
        "--rebalance-days", str(rebalance),
        "--stop-loss", "0.12",
        "--trailing", "0.12",
        "--output", str(out),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    metrics = pd.read_csv(out / "metrics.csv")
    stopped = metrics[metrics["version"] == "stopped"].iloc[0].to_dict()
    daily = pd.read_csv(out / "daily.csv", index_col=0, parse_dates=True)
    return {"metrics": stopped, "daily": daily, "dir": out}


def perf(returns: pd.Series) -> dict:
    returns = returns.dropna()
    eq = (1 + returns).cumprod()
    n = len(returns)
    years = n / 252
    cagr = eq.iloc[-1] ** (1 / years) - 1 if years > 0 and eq.iloc[-1] > 0 else np.nan
    dd = eq / eq.cummax() - 1
    return {
        "days": n,
        "total_return": float(eq.iloc[-1] - 1),
        "cagr": float(cagr),
        "sharpe": float(returns.mean() / returns.std(ddof=1) * np.sqrt(252)) if len(returns) > 1 and returns.std(ddof=1) > 0 else 0.0,
        "max_drawdown": float(dd.min()),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="reports/walkforward")
    parser.add_argument("--reuse", action="store_true")
    args = parser.parse_args()
    root = Path(args.out)
    root.mkdir(parents=True, exist_ok=True)

    results = []
    for fold_idx, (train_start, train_end, test_start, test_end) in enumerate(FOLDS, 1):
        print(f"fold {fold_idx}: train {train_start}~{train_end} -> test {test_start}~{test_end}")
        candidates = []
        for rebalance, confirm in itertools.product(REBALANCE, CONFIRM):
            tag = f"fold{fold_idx}_train_r{rebalance}_c{confirm}"
            result = run_one(root, train_start, train_end, rebalance, confirm, tag, reuse=args.reuse)
            stopped = apply_stops(result["dir"], rebalance, tag, root, reuse=args.reuse)
            result.update({"rebalance": rebalance, "confirm": confirm, "stopped": stopped})
            candidates.append(result)
        best = max(
            candidates,
            key=lambda x: (
                float(x["stopped"]["metrics"].get("sharpe") or -999),
                float(x["stopped"]["metrics"].get("total_return") or -999),
            ),
        )
        chosen = {"rebalance": best["rebalance"], "confirm": best["confirm"]}
        print("  chosen", chosen, "train stopped sharpe", best["stopped"]["metrics"].get("sharpe"))
        test = run_one(root, test_start, test_end, chosen["rebalance"], chosen["confirm"], f"fold{fold_idx}_test", reuse=args.reuse)
        test_stopped = apply_stops(test["dir"], chosen["rebalance"], f"fold{fold_idx}_test", root, reuse=args.reuse)
        results.append(
            {
                "fold": fold_idx,
                "train_start": train_start,
                "train_end": train_end,
                "test_start": test_start,
                "test_end": test_end,
                "chosen_rebalance": chosen["rebalance"],
                "chosen_confirm": chosen["confirm"],
                "train_sharpe": best["stopped"]["metrics"].get("sharpe"),
                "test_metrics": test_stopped["metrics"],
                "test_daily": test_stopped["daily"],
            }
        )

    # aggregate OOS
    oos = pd.concat([r["test_daily"] for r in results]).sort_index()
    strategy_perf = perf(oos["stopped_return"])
    benchmark_perf = perf(oos["benchmark_return"])

    rows = []
    for r in results:
        rows.append(
            {
                "fold": r["fold"],
                "train": f"{r['train_start']}~{r['train_end']}",
                "test": f"{r['test_start']}~{r['test_end']}",
                "rebalance": r["chosen_rebalance"],
                "confirm": r["chosen_confirm"],
                "train_sharpe": r["train_sharpe"],
                "test_return": r["test_metrics"].get("total_return"),
                "test_sharpe": r["test_metrics"].get("sharpe"),
                "test_mdd": r["test_metrics"].get("max_drawdown"),
            }
        )
    frame = pd.DataFrame(rows)
    frame.to_csv(root / "folds.csv", index=False, encoding="utf-8")
    lines = [
        "# Sector rotation walk-forward",
        "",
        "| Fold | Train | Test | Rebalance | Confirm | Train Stop Sharpe | Test Return | Test Sharpe | Test MDD |",
        "|---:|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        lines.append(
            f"| {row['fold']} | {row['train']} | {row['test']} | {row['rebalance']} | {row['confirm']} | "
            f"{row['train_sharpe']:.2f} | {row['test_return']:.2%} | {row['test_sharpe']:.2f} | {row['test_mdd']:.2%} |"
        )
    lines += [
        "",
        "## OOS aggregate",
        "",
        "| Metric | Strategy | Benchmark |",
        "|---|---:|---:|",
        f"| Total return | {strategy_perf['total_return']:.2%} | {benchmark_perf['total_return']:.2%} |",
        f"| CAGR | {strategy_perf['cagr']:.2%} | {benchmark_perf['cagr']:.2%} |",
        f"| Sharpe | {strategy_perf['sharpe']:.2f} | {benchmark_perf['sharpe']:.2f} |",
        f"| Max DD | {strategy_perf['max_drawdown']:.2%} | {benchmark_perf['max_drawdown']:.2%} |",
        "",
        "> Train 以 stopped Sharpe 選參數；test 套 12% trailing stop，只做 OOS。參數網格 rebalance={5,10,20}, confirm={2,3,5}。",
    ]
    (root / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (root / "oos_daily.csv").write_text(oos.to_csv(), encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
