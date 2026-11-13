"""Walk-forward 分析（避免過擬合）。

流程：
    用「樣本內（IS）」資料做參數網格搜尋，選出最佳參數
    → 用緊接的「樣本外（OOS）」資料驗證
    → 往前滾動 step_days，重複
    → 把所有 OOS 段串成連續績效

這樣選參數的過程完全看不到 OOS 資料，比「全資料回測挑最佳參數」誠實得多。

用法（CLI）：
    python -m tw_futures walkforward --days 120 \
        --is-days 40 --oos-days 10 \
        --grid fast=5,10,20 --grid slow=20,30,60
"""

from __future__ import annotations

import itertools
import json
import math
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

import pandas as pd

from .broker.paper import PaperBroker
from .config import Config
from .contracts import ContractSpec
from .data.base import DataError, DataFeed
from .engine.backtest import BacktestEngine
from .logger import get_logger
from .metrics import compute_metrics
from .models import TradeRecord
from .risk.manager import RiskManager
from .strategy import create_strategy

log = get_logger("walkforward")


# ---------------------------------------------------------------------------
# 工具函式
# ---------------------------------------------------------------------------
class SlicedFeed(DataFeed):
    """把預先載入的完整 K 線依日期切片，避免每個視窗重複抓資料。"""

    def __init__(self, frames: Dict[str, pd.DataFrame]):
        self.frames = frames

    def load(self, spec: ContractSpec, start: date, end: date) -> pd.DataFrame:
        frame = self.frames.get(spec.underlying)
        if frame is None or frame.empty:
            return pd.DataFrame()
        mask = (frame.index.date >= start) & (frame.index.date <= end)
        return frame.loc[mask]

    def describe(self) -> str:
        return "SlicedFeed"


def iter_windows(
    n_dates: int,
    is_days: int,
    oos_days: int,
    step_days: Optional[int] = None,
    anchored: bool = False,
):
    """產生 (is_start, is_end, oos_end) 的索引三元組（皆為半開區間）。

    - rolling（預設）：IS 視窗跟著往前移動。
    - anchored：IS 從第一筆資料累積到當前位置（樣本內越來越長）。
    """
    step = step_days or oos_days
    if step <= 0:
        raise ValueError("step_days 必須 > 0")
    i = 0
    while i + is_days + oos_days <= n_dates:
        is_start = 0 if anchored else i
        is_end = i + is_days
        yield is_start, is_end, is_end + oos_days
        i += step


def expand_grid(
    grid: Dict[str, List[Any]], base_params: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """把 {param: [v1, v2]} 展開成所有組合，並與策略基底參數合併。"""
    keys = list(grid)
    if not keys:
        return [dict(base_params)]
    combos: List[Dict[str, Any]] = []
    for values in itertools.product(*(grid[key] for key in keys)):
        params = dict(base_params)
        params.update(dict(zip(keys, values)))
        combos.append(params)
    return combos


def score_metrics(metrics: Dict[str, Any], objective: str) -> float:
    """把績效指標轉成越大越好的分數；缺值／NaN 視為最差。"""
    if not metrics:
        return float("-inf")
    if objective == "net_profit":
        value = float(metrics.get("final_equity", 0.0)) - float(
            metrics.get("initial_equity", 0.0)
        )
    else:
        value = metrics.get(objective)
    if value is None:
        return float("-inf")
    try:
        value = float(value)
    except (TypeError, ValueError):
        return float("-inf")
    if math.isnan(value):
        return float("-inf")
    if math.isinf(value):
        return float("-inf") if value < 0 else 1e12
    return value


def _params_text(params: Dict[str, Any], keys: Iterable[str]) -> str:
    return "/".join(f"{key}={params.get(key)}" for key in keys)


# ---------------------------------------------------------------------------
# 結果物件
# ---------------------------------------------------------------------------
@dataclass
class WindowResult:
    index: int
    is_start: date
    is_end: date
    oos_start: date
    oos_end: date
    params: Dict[str, Any]
    is_score: float
    is_metrics: Dict[str, Any]
    oos_metrics: Dict[str, Any]
    oos_trades: List[TradeRecord]
    oos_equity: pd.DataFrame
    meets_min_trades: bool = True


@dataclass
class WalkForwardResult:
    windows: List[WindowResult]
    oos_equity: pd.DataFrame
    oos_trades: List[TradeRecord]
    metrics: Dict[str, Any]
    param_stability: pd.DataFrame
    objective: str
    grid: Dict[str, List[Any]]
    is_days: int
    oos_days: int
    step_days: int
    initial_equity: float
    config_summary: str = ""

    @property
    def walk_forward_efficiency(self) -> Optional[float]:
        """OOS 年化 / IS 年化（越大越好；>0.5 算可接受，<0 表示樣本外失效）。"""
        is_ann = [
            float(w.is_metrics["annualized_return"])
            for w in self.windows
            if w.is_metrics.get("annualized_return") is not None
        ]
        oos_ann = [
            float(w.oos_metrics["annualized_return"])
            for w in self.windows
            if w.oos_metrics.get("annualized_return") is not None
        ]
        if not is_ann or not oos_ann:
            return None
        mean_is = sum(is_ann) / len(is_ann)
        mean_oos = sum(oos_ann) / len(oos_ann)
        # 樣本內年化 <= 0 時，比值沒有經濟意義（例：IS 虧、OOS 賺）
        if mean_is <= 1e-9:
            return None
        return mean_oos / mean_is

    def summary_text(self) -> str:
        head = [
            "=" * 78,
            "  Walk-forward 分析結果",
            "=" * 78,
            f"  資料期間        : {self.windows[0].is_start} ~ {self.windows[-1].oos_end}",
            f"  樣本內 / 外     : {self.is_days} 天 / {self.oos_days} 天，步進 {self.step_days} 天",
            f"  參數網格        : {self.grid}",
            f"  目標函數        : {self.objective}",
            f"  視窗數          : {len(self.windows)}",
            "-" * 78,
            "  每窗結果（IS=樣本內，OOS=樣本外）",
            f"  {'#':>2} {'IS 期間':<21} {'OOS 期間':<21} {'參數':<22} "
            f"{'IS分數':>8} {'OOS報酬':>8} {'OOS筆數':>7}",
        ]
        keys = list(self.grid)
        rows = []
        for w in self.windows:
            oos_return = w.oos_metrics.get("total_return", 0.0) or 0.0
            rows.append(
                f"  {w.index + 1:>2} "
                f"{w.is_start}~{w.is_end}  "
                f"{w.oos_start}~{w.oos_end}  "
                f"{_params_text(w.params, keys):<22} "
                f"{w.is_score:>8.2f} "
                f"{oos_return:>7.2%} "
                f"{w.oos_metrics.get('trades', 0):>7}"
            )
        m = self.metrics
        wfe = self.walk_forward_efficiency
        tail = [
            "-" * 78,
            "  樣本外（OOS）彙總",
            f"    期末權益      : {m.get('final_equity'):,.0f}",
            f"    總報酬率      : {m.get('total_return', 0.0):.2%}",
            f"    年化報酬率    : "
            f"{(m.get('annualized_return') if m.get('annualized_return') is not None else float('nan')):.2%}",
            f"    最大回撤      : {m.get('max_drawdown', 0.0):.2%}",
            f"    夏普比率      : {m.get('sharpe', 0.0):.2f}",
            f"    交易筆數      : {m.get('trades', 0)}",
            f"    勝率          : {m.get('win_rate', 0.0):.2%}",
            f"    Walk-forward 效率 : "
            f"{'n/a' if wfe is None else f'{wfe:.2f}'}",
            "-" * 78,
            "  參數穩定度（被選中的次數）",
        ]
        if not self.param_stability.empty:
            for key in keys:
                subset = self.param_stability[self.param_stability["param"] == key]
                parts = [
                    f"{row['value']}({int(row['count'])})"
                    for _, row in subset.iterrows()
                ]
                tail.append(f"    {key:<10}: {', '.join(parts)}")
        tail.append("=" * 78)
        return "\n".join(head + rows + tail)


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
class WalkForward:
    def __init__(
        self,
        config: Config,
        feed: DataFeed,
        objective: str = "sharpe",
        min_trades: int = 3,
        warmup_days: int = 5,
        anchored: bool = False,
        progress: Optional[Callable[[str], None]] = None,
    ):
        self.config = config
        self.feed = feed
        self.objective = objective
        self.min_trades = int(min_trades)
        self.warmup_days = int(warmup_days)
        self.anchored = bool(anchored)
        self.progress = progress or (lambda message: log.info(message))

    # ------------------------------------------------------------------
    def _run_backtest(
        self,
        feed: DataFeed,
        params: Dict[str, Any],
        start: date,
        end: date,
        warmup_start: date,
        initial_equity: float,
    ):
        strategy = create_strategy(self.config.strategy.name, params)
        broker = PaperBroker(initial_equity, self.config.costs)
        engine = BacktestEngine(
            self.config,
            feed,
            strategy,
            RiskManager(self.config.risk),
            broker,
        )
        return engine.run(start, end, warmup_start=warmup_start)

    # ------------------------------------------------------------------
    def run(
        self,
        start: date,
        end: date,
        is_days: int,
        oos_days: int,
        step_days: Optional[int],
        grid: Dict[str, List[Any]],
        base_params: Optional[Dict[str, Any]] = None,
    ) -> WalkForwardResult:
        # 1) 一次載入完整資料，之後用 SlicedFeed 切片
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
            raise DataError("所有標的都沒有資料，無法做 walk-forward")

        sliced = SlicedFeed(frames)
        dates = sorted({d for frame in frames.values() for d in frame.index.date})
        step = step_days or oos_days
        if step < oos_days:
            raise ValueError(
                "step_days 不可小於 oos_days，否則樣本外區間會重疊、串接後績效會重複計算"
            )
        if step > oos_days:
            log.warning(
                "step_days (%d) 大於 oos_days (%d)：樣本外區間之間會有空窗，"
                "但不會重複計算",
                step,
                oos_days,
            )
        windows = list(iter_windows(len(dates), is_days, oos_days, step, self.anchored))
        if not windows:
            raise ValueError(
                f"資料只有 {len(dates)} 個交易日，不足一個視窗 "
                f"（需要 {is_days + oos_days} 天）"
            )

        combos = expand_grid(grid, base_params or self.config.strategy.params)
        self.progress(
            f"Walk-forward：{len(dates)} 個交易日、{len(windows)} 個視窗、"
            f"{len(combos)} 組參數（objective={self.objective}）"
        )

        results: List[WindowResult] = []
        oos_curves: List[pd.DataFrame] = []
        oos_trades: List[TradeRecord] = []
        current_equity = float(self.config.risk.equity)
        keys = list(grid)

        for index, (is_start_i, is_end_i, oos_end_i) in enumerate(windows):
            is_start = dates[is_start_i]
            is_end = dates[is_end_i - 1]
            oos_start = dates[is_end_i]
            oos_end = dates[oos_end_i - 1]
            warmup_is = dates[max(0, is_start_i - self.warmup_days)]
            warmup_oos = dates[max(0, is_end_i - self.warmup_days)]

            # 2) 樣本內參數搜尋
            best: Optional[Tuple[float, Dict[str, Any], Any]] = None
            for params in combos:
                try:
                    result = self._run_backtest(
                        sliced,
                        params,
                        is_start,
                        is_end,
                        warmup_is,
                        self.config.risk.equity,
                    )
                except (ValueError, DataError) as exc:
                    log.debug("參數 %s 無法回測：%s", params, exc)
                    continue
                raw_score = score_metrics(result.metrics, self.objective)
                meets = int(result.metrics.get("trades", 0)) >= self.min_trades
                # 未達最低交易筆數者降級，但仍保留作為備援
                effective = raw_score if meets else raw_score - 1e6
                if best is None or effective > best[0]:
                    best = (effective, params, result)

            if best is None:
                raise RuntimeError(f"第 {index + 1} 個視窗沒有任何參數可以回測")

            _, best_params, is_result = best
            meets_min = int(is_result.metrics.get("trades", 0)) >= self.min_trades

            # 3) 樣本外驗證（用目前的累積權益，模擬資金複利）
            oos_result = self._run_backtest(
                sliced,
                best_params,
                oos_start,
                oos_end,
                warmup_oos,
                current_equity,
            )
            current_equity = float(oos_result.metrics["final_equity"])

            window = WindowResult(
                index=index,
                is_start=is_start,
                is_end=is_end,
                oos_start=oos_start,
                oos_end=oos_end,
                params=best_params,
                is_score=float(score_metrics(is_result.metrics, self.objective)),
                is_metrics=is_result.metrics,
                oos_metrics=oos_result.metrics,
                oos_trades=list(oos_result.trades),
                oos_equity=oos_result.equity_curve,
                meets_min_trades=meets_min,
            )
            results.append(window)
            oos_curves.append(oos_result.equity_curve)
            oos_trades.extend(oos_result.trades)
            self.progress(
                f"視窗 {index + 1}/{len(windows)}：IS {is_start}~{is_end} "
                f"{_params_text(best_params, keys)}｜"
                f"OOS {oos_start}~{oos_end} 報酬 "
                f"{oos_result.metrics.get('total_return', 0.0):.2%}"
            )

        # 4) 串接 OOS 權益曲線
        equity = pd.concat(oos_curves).sort_index()
        equity = equity[~equity.index.duplicated(keep="last")]
        equity["drawdown"] = equity["equity"] / equity["equity"].cummax() - 1.0

        metrics = compute_metrics(equity, oos_trades, self.config.risk.equity)
        stability = _param_stability(results, grid)
        return WalkForwardResult(
            windows=results,
            oos_equity=equity,
            oos_trades=oos_trades,
            metrics=metrics,
            param_stability=stability,
            objective=self.objective,
            grid=grid,
            is_days=is_days,
            oos_days=oos_days,
            step_days=step,
            initial_equity=float(self.config.risk.equity),
            config_summary=self.config.summary(),
        )


def _param_stability(
    windows: List[WindowResult], grid: Dict[str, List[Any]]
) -> pd.DataFrame:
    if not windows:
        return pd.DataFrame(columns=["param", "value", "count", "pct"])
    total = len(windows)
    rows = []
    for key in grid:
        counter = Counter(window.params.get(key) for window in windows)
        for value, count in counter.items():
            rows.append(
                {
                    "param": key,
                    "value": str(value),
                    "count": count,
                    "pct": count / total,
                }
            )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 輸出
# ---------------------------------------------------------------------------
def save_walkforward_outputs(
    result: WalkForwardResult, output_dir: str | Path
) -> Dict[str, Path]:
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    paths: Dict[str, Path] = {}
    keys = list(result.grid)

    window_rows = []
    for w in result.windows:
        row = {
            "index": w.index + 1,
            "is_start": w.is_start,
            "is_end": w.is_end,
            "oos_start": w.oos_start,
            "oos_end": w.oos_end,
            "params": json.dumps(w.params, ensure_ascii=False, sort_keys=True),
            "is_score": w.is_score,
            "is_trades": w.is_metrics.get("trades"),
            "is_return": w.is_metrics.get("total_return"),
            "oos_trades": w.oos_metrics.get("trades"),
            "oos_return": w.oos_metrics.get("total_return"),
            "oos_max_drawdown": w.oos_metrics.get("max_drawdown"),
            "oos_sharpe": w.oos_metrics.get("sharpe"),
            "meets_min_trades": w.meets_min_trades,
        }
        for key in keys:
            row[f"param_{key}"] = w.params.get(key)
        window_rows.append(row)
    windows_path = directory / "windows.csv"
    pd.DataFrame(window_rows).to_csv(windows_path, index=False, encoding="utf-8")
    paths["windows"] = windows_path

    if not result.oos_equity.empty:
        equity_path = directory / "oos_equity.csv"
        result.oos_equity.to_csv(equity_path, encoding="utf-8")
        paths["oos_equity"] = equity_path

    trades_path = directory / "oos_trades.csv"
    pd.DataFrame(
        [
            {
                "symbol": t.symbol,
                "side": t.side.value,
                "qty": t.qty,
                "entry_ts": t.entry_ts,
                "entry_price": t.entry_price,
                "exit_ts": t.exit_ts,
                "exit_price": t.exit_price,
                "net_pnl": t.net_pnl,
                "fees": t.fees,
                "exit_reason": t.exit_reason,
            }
            for t in result.oos_trades
        ]
    ).to_csv(trades_path, index=False, encoding="utf-8")
    paths["oos_trades"] = trades_path

    stability_path = directory / "param_stability.csv"
    result.param_stability.to_csv(stability_path, index=False, encoding="utf-8")
    paths["param_stability"] = stability_path

    metrics_path = directory / "metrics.json"
    payload = dict(result.metrics)
    payload["walk_forward_efficiency"] = result.walk_forward_efficiency
    metrics_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    paths["metrics"] = metrics_path

    summary_path = directory / "summary.txt"
    summary_path.write_text(
        result.config_summary + "\n\n" + result.summary_text(), encoding="utf-8"
    )
    paths["summary"] = summary_path
    return paths


# ---------------------------------------------------------------------------
# 寫入交易日誌（供 dashboard 顯示）
# ---------------------------------------------------------------------------
def log_walkforward_result(journal, result: WalkForwardResult) -> None:
    """把 WF 的 OOS 權益/交易與研究摘要寫進 journal。"""
    if journal is None:
        return

    for ts, row in result.oos_equity.iterrows():
        journal.log_equity(
            ts,
            float(row.get("equity", 0.0)),
            float(row.get("realized", 0.0) or 0.0),
            float(row.get("unrealized", 0.0) or 0.0),
            float(row.get("margin_used", 0.0) or 0.0),
        )
    for trade in result.oos_trades:
        journal.log_trade(trade)

    def _window_payload(window: WindowResult) -> Dict[str, Any]:
        def metrics_subset(metrics: Dict[str, Any]) -> Dict[str, Any]:
            return {
                key: metrics.get(key)
                for key in ("total_return", "trades", "sharpe", "max_drawdown")
            }

        return {
            "index": window.index + 1,
            "is_start": window.is_start.isoformat(),
            "is_end": window.is_end.isoformat(),
            "oos_start": window.oos_start.isoformat(),
            "oos_end": window.oos_end.isoformat(),
            "params": window.params,
            "is_score": window.is_score,
            "is_metrics": metrics_subset(window.is_metrics),
            "oos_metrics": metrics_subset(window.oos_metrics),
            "meets_min_trades": window.meets_min_trades,
        }

    journal.log_research(
        "walkforward",
        {
            "objective": result.objective,
            "grid": result.grid,
            "is_days": result.is_days,
            "oos_days": result.oos_days,
            "step_days": result.step_days,
            "initial_equity": result.initial_equity,
            "metrics": result.metrics,
            "walk_forward_efficiency": result.walk_forward_efficiency,
            "param_stability": result.param_stability.to_dict(orient="records"),
            "windows": [_window_payload(window) for window in result.windows],
        },
    )
