"""多策略 Walk-forward 比較。

對同一段資料、同一組 WF 窗口，分別跑多個策略的 walk-forward，
然後比較：
- 各策略的樣本外（OOS）績效
- 策略之間的日報酬相關性（越低越能分散）
- 依權重組成的「策略組合」OOS 權益曲線

用法：
    python -m tw_futures compare --days 160 --is-days 30 --oos-days 10
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import numpy as np
import pandas as pd

from .config import Config
from .contracts import ContractSpec
from .data.base import DataError, DataFeed
from .logger import get_logger
from .metrics import compute_metrics
from .strategy import STRATEGIES
from .walkforward import (
    SlicedFeed,
    WalkForward,
    WalkForwardResult,
    save_walkforward_outputs,
)

log = get_logger("multi_walkforward")


@dataclass
class StrategyRun:
    name: str
    weight: float
    initial_equity: float
    result: WalkForwardResult


@dataclass
class MultiWalkForwardResult:
    runs: List[StrategyRun]
    combined_equity: pd.DataFrame
    combined_metrics: Dict[str, Any]
    correlation: pd.DataFrame
    strategy_metrics: pd.DataFrame
    weights: Dict[str, float]
    total_initial_equity: float
    objective: str
    is_days: int
    oos_days: int
    step_days: int

    # ------------------------------------------------------------------
    def summary_text(self) -> str:
        header = [
            "=" * 82,
            "  多策略 Walk-forward 比較",
            "=" * 82,
            f"  期間        : {self.runs[0].result.windows[0].is_start} ~ "
            f"{self.runs[0].result.windows[-1].oos_end}",
            f"  窗口        : IS {self.is_days} 天 / OOS {self.oos_days} 天，"
            f"步進 {self.step_days} 天（{len(self.runs[0].result.windows)} 窗）",
            f"  目標函數    : {self.objective}",
            f"  權重        : "
            + ", ".join(f"{k}={v:.0%}" for k, v in self.weights.items()),
            "-" * 82,
            "  各策略樣本外表現",
            f"  {'策略':<16} {'權重':>6} {'總報酬':>9} {'年化':>9} {'最大回撤':>9} "
            f"{'夏普':>7} {'筆數':>6} {'勝率':>7} {'WFE':>7}",
        ]
        rows = []
        for row in self.strategy_metrics.itertuples(index=False):
            wfe = getattr(row, "wfe", None)
            rows.append(
                f"  {row.strategy:<16} {row.weight:>5.0%} "
                f"{row.total_return:>8.2%} "
                f"{(row.annualized_return if row.annualized_return is not None else float('nan')):>8.2%} "
                f"{row.max_drawdown:>8.2%} "
                f"{row.sharpe:>7.2f} "
                f"{row.trades:>6} "
                f"{row.win_rate:>6.1%} "
                f"{('n/a' if wfe is None else f'{wfe:.2f}'):>7}"
            )

        corr = self.correlation
        corr_lines = ["  OOS 日報酬相關性（越低越能分散）"]
        names = list(corr.columns)
        width = max(16, max(len(name) for name in names) + 2)
        corr_lines.append("  " + " " * 18 + "".join(f"{name:>{width}}" for name in names))
        for name in names:
            values = "".join(
                f"{corr.loc[name, other]:>{width}.2f}"
                if not pd.isna(corr.loc[name, other])
                else f"{'n/a':>{width}}"
                for other in names
            )
            corr_lines.append(f"  {name:<18}{values}")

        m = self.combined_metrics
        tail = [
            "-" * 82,
            "  策略組合（依權重）樣本外表現",
            f"    期末權益      : {m.get('final_equity'):,.0f}",
            f"    總報酬率      : {m.get('total_return', 0.0):.2%}",
            f"    年化報酬率    : "
            f"{(m.get('annualized_return') if m.get('annualized_return') is not None else float('nan')):.2%}",
            f"    最大回撤      : {m.get('max_drawdown', 0.0):.2%}",
            f"    夏普比率      : {m.get('sharpe', 0.0):.2f}",
            f"    交易筆數      : {m.get('trades', 0)}",
            f"    勝率          : {m.get('win_rate', 0.0):.2%}",
            "=" * 82,
        ]
        return "\n".join(header + rows + [""] + corr_lines + tail)


class MultiWalkForward:
    def __init__(
        self,
        config: Config,
        feed: DataFeed,
        objective: str = "sharpe",
        min_trades: int = 3,
        warmup_days: int = 5,
        anchored: bool = False,
        progress=None,
    ):
        self.config = config
        self.feed = feed
        self.objective = objective
        self.min_trades = int(min_trades)
        self.warmup_days = int(warmup_days)
        self.anchored = bool(anchored)
        self.progress = progress or (lambda message: log.info(message))

    # ------------------------------------------------------------------
    def run(
        self,
        start: date,
        end: date,
        is_days: int,
        oos_days: int,
        step_days: Optional[int],
        strategies: Optional[Sequence[str]] = None,
        weights: Optional[Sequence[float]] = None,
        grids: Optional[Dict[str, Dict[str, List[Any]]]] = None,
    ) -> MultiWalkForwardResult:
        names = list(strategies or STRATEGIES.keys())
        if not names:
            raise ValueError("至少需要一個策略")
        for name in names:
            if name not in STRATEGIES:
                raise KeyError(f"未知策略：{name}（可用：{sorted(STRATEGIES)}）")
        if len(set(names)) != len(names):
            raise ValueError("策略名稱不可重複")

        if weights is None:
            raw_weights = [1.0] * len(names)
        else:
            raw_weights = [float(value) for value in weights]
        if len(raw_weights) != len(names):
            raise ValueError("weights 數量必須與 strategies 數量相同")
        if any(value <= 0 for value in raw_weights):
            raise ValueError("weights 必須全部 > 0")
        total_weight = sum(raw_weights)
        normalized = [value / total_weight for value in raw_weights]
        weight_map = dict(zip(names, normalized))

        # 一次載入資料，所有策略共用同一份切片
        frames: Dict[str, pd.DataFrame] = {}
        for symbol_cfg in self.config.symbols:
            spec = ContractSpec.from_symbol_config(symbol_cfg)
            try:
                frame = self.feed.load(spec, start, end)
            except DataError as exc:
                log.warning("%s 資料讀取失敗，略過：%s", spec.underlying, exc)
                continue
            if frame is not None and not frame.empty:
                frames[spec.underlying] = frame
        if not frames:
            raise DataError("所有標的都沒有資料，無法做多策略比較")
        sliced = SlicedFeed(frames)

        total_equity = float(self.config.risk.equity)
        runs: List[StrategyRun] = []
        for name, weight in zip(names, normalized):
            strategy_cls = STRATEGIES[name]
            strategy_cfg = replace(
                self.config.strategy,
                name=name,
                params=strategy_cls.default_params(),
            )
            equity_i = total_equity * weight
            cfg_i = replace(
                self.config,
                strategy=strategy_cfg,
                risk=replace(self.config.risk, equity=equity_i),
            )
            grid = (grids or {}).get(name) or strategy_cls.default_grid()
            if not grid:
                raise ValueError(f"{name} 沒有預設網格，請提供 grids")

            self.progress(
                f"開始 {name}（權重 {weight:.0%}，初始權益 {equity_i:,.0f}，"
                f"{len(grid)} 組參數網格）"
            )
            runner = WalkForward(
                cfg_i,
                sliced,
                objective=self.objective,
                min_trades=self.min_trades,
                warmup_days=self.warmup_days,
                anchored=self.anchored,
                progress=self.progress,
            )
            result = runner.run(
                start,
                end,
                is_days=is_days,
                oos_days=oos_days,
                step_days=step_days,
                grid=grid,
                base_params=strategy_cfg.params,
            )
            runs.append(
                StrategyRun(
                    name=name,
                    weight=weight,
                    initial_equity=equity_i,
                    result=result,
                )
            )

        combined, correlation = self._combine(runs, total_equity)
        combined_trades = [trade for run in runs for trade in run.result.oos_trades]
        combined_metrics = compute_metrics(combined, combined_trades, total_equity)

        strategy_rows = []
        for run in runs:
            metrics = run.result.metrics
            strategy_rows.append(
                {
                    "strategy": run.name,
                    "weight": run.weight,
                    "initial_equity": run.initial_equity,
                    "final_equity": metrics.get("final_equity"),
                    "total_return": metrics.get("total_return"),
                    "annualized_return": metrics.get("annualized_return"),
                    "max_drawdown": metrics.get("max_drawdown"),
                    "sharpe": metrics.get("sharpe"),
                    "trades": metrics.get("trades"),
                    "win_rate": metrics.get("win_rate"),
                    "wfe": run.result.walk_forward_efficiency,
                }
            )
        strategy_metrics = pd.DataFrame(strategy_rows)

        return MultiWalkForwardResult(
            runs=runs,
            combined_equity=combined,
            combined_metrics=combined_metrics,
            correlation=correlation,
            strategy_metrics=strategy_metrics,
            weights=weight_map,
            total_initial_equity=total_equity,
            objective=self.objective,
            is_days=is_days,
            oos_days=oos_days,
            step_days=step_days or oos_days,
        )

    # ------------------------------------------------------------------
    @staticmethod
    def _combine(
        runs: List[StrategyRun], total_equity: float
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        equity_series = {}
        margin_series = {}
        for run in runs:
            curve = run.result.oos_equity
            equity_series[run.name] = curve["equity"]
            margin_series[run.name] = curve["margin_used"]

        combined = pd.concat(equity_series, axis=1).sort_index()
        for run in runs:
            if run.name in combined.columns:
                combined[run.name] = combined[run.name].fillna(run.initial_equity)
        combined["equity"] = combined[list(equity_series)].sum(axis=1)
        margins = pd.concat(margin_series, axis=1).sort_index()
        combined["margin_used"] = margins.reindex(combined.index).fillna(0.0).sum(axis=1)
        combined["drawdown"] = combined["equity"] / combined["equity"].cummax() - 1.0

        # 日報酬相關性
        daily = {}
        for run in runs:
            curve = run.result.oos_equity["equity"]
            daily[run.name] = curve.groupby(curve.index.date).last()
        daily_frame = pd.DataFrame(daily).sort_index()
        returns = daily_frame.pct_change().dropna(how="all")
        names = [run.name for run in runs]
        if len(returns) >= 2:
            correlation = returns.corr()
        else:
            correlation = pd.DataFrame(
                np.eye(len(names)), index=names, columns=names
            )
        return combined, correlation


def save_multi_walkforward_outputs(
    result: MultiWalkForwardResult, output_dir: str | Path
) -> Dict[str, Path]:
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    paths: Dict[str, Path] = {}

    metrics_path = directory / "strategy_metrics.csv"
    result.strategy_metrics.to_csv(metrics_path, index=False, encoding="utf-8")
    paths["strategy_metrics"] = metrics_path

    corr_path = directory / "correlation.csv"
    result.correlation.to_csv(corr_path, encoding="utf-8")
    paths["correlation"] = corr_path

    combined_path = directory / "combined_equity.csv"
    result.combined_equity.to_csv(combined_path, encoding="utf-8")
    paths["combined_equity"] = combined_path

    metrics_json = directory / "combined_metrics.json"
    payload = dict(result.combined_metrics)
    payload["weights"] = result.weights
    metrics_json.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    paths["combined_metrics"] = metrics_json

    summary_path = directory / "summary.txt"
    summary_path.write_text(result.summary_text(), encoding="utf-8")
    paths["summary"] = summary_path

    for run in result.runs:
        sub = save_walkforward_outputs(run.result, directory / run.name)
        for key, path in sub.items():
            paths[f"{run.name}/{key}"] = path
    return paths


# ---------------------------------------------------------------------------
# 寫入交易日誌（供 dashboard 顯示）
# ---------------------------------------------------------------------------
def log_multi_walkforward_result(journal, result: MultiWalkForwardResult) -> None:
    """把多策略比較的組合權益/交易與研究摘要寫進 journal。"""
    if journal is None:
        return

    for ts, row in result.combined_equity.iterrows():
        journal.log_equity(
            ts,
            float(row.get("equity", 0.0)),
            0.0,
            0.0,
            float(row.get("margin_used", 0.0) or 0.0),
        )
    for run in result.runs:
        for trade in run.result.oos_trades:
            journal.log_trade(trade)

    journal.log_research(
        "compare",
        {
            "weights": result.weights,
            "correlation": result.correlation.to_dict(),
            "strategy_metrics": result.strategy_metrics.to_dict(orient="records"),
            "combined_metrics": result.combined_metrics,
            "runs": {
                run.name: {
                    "weight": run.weight,
                    "metrics": run.result.metrics,
                    "walk_forward_efficiency": run.result.walk_forward_efficiency,
                }
                for run in result.runs
            },
        },
    )
