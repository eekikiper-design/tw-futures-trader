"""策略註冊表：`python -m tw_futures strategies` 會列出所有可用策略。"""

from __future__ import annotations

from typing import Any, Dict, List, Type

from .base import Strategy
from .ma_cross import MACrossStrategy
from .mean_reversion import MeanReversionStrategy
from .pbd import PBDStrategy
from .market_profile_80 import MarketProfile80Strategy
from .opening_range_breakout import OpeningRangeBreakoutStrategy
from .range_reversal import RangeReversalStrategy
from .rsi_kd_macd import RSIKDMACDStrategy

STRATEGIES: Dict[str, Type[Strategy]] = {
    MACrossStrategy.name: MACrossStrategy,
    MeanReversionStrategy.name: MeanReversionStrategy,
    PBDStrategy.name: PBDStrategy,
    MarketProfile80Strategy.name: MarketProfile80Strategy,
    OpeningRangeBreakoutStrategy.name: OpeningRangeBreakoutStrategy,
    RangeReversalStrategy.name: RangeReversalStrategy,
    RSIKDMACDStrategy.name: RSIKDMACDStrategy,
}

# 研究狀態：verified=通過前視gate+IS/OOS；unverified=未經完整驗證；no-go=已否定
# 對齊 docs/research/STRATEGY_STATUS.md（2026-11-19 檢討）
STRATEGY_STATUS: Dict[str, str] = {
    name: "unverified" for name in STRATEGIES
}


def create_strategy(name: str, params: Dict[str, Any] | None = None) -> Strategy:
    cls = STRATEGIES.get(name)
    if cls is None:
        raise KeyError(f"未知策略：{name}（可用：{sorted(STRATEGIES)}）")
    strategy = cls(params or {})
    _check_lookahead(name, cls)
    return strategy


def _check_lookahead(name: str, cls: Type[Strategy]) -> None:
    """建立策略時跑前視 gate；發現「確定前視」只警告、不阻擋（避免影響既有流程）。"""
    try:
        from ..lookahead_gate import scan_callable

        violations = scan_callable(cls)
        errors = [v for v in violations if v.severity == "error"]
        if errors:
            import logging

            log = logging.getLogger("tw_futures.strategy")
            for v in errors:
                log.warning("策略 %s 前視違規：%s", name, v)
    except Exception:  # pragma: no cover - 前視檢查不應阻擋策略建立
        pass


def list_strategies() -> Dict[str, Dict[str, Any]]:
    return {name: cls.default_params() for name, cls in STRATEGIES.items()}


def strategy_grids() -> Dict[str, Dict[str, List[Any]]]:
    return {name: cls.default_grid() for name, cls in STRATEGIES.items()}


__all__ = [
    "STRATEGIES",
    "Strategy",
    "create_strategy",
    "list_strategies",
    "strategy_grids",
]
