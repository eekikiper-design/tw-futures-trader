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


def create_strategy(name: str, params: Dict[str, Any] | None = None) -> Strategy:
    cls = STRATEGIES.get(name)
    if cls is None:
        raise KeyError(f"未知策略：{name}（可用：{sorted(STRATEGIES)}）")
    return cls(params or {})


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
