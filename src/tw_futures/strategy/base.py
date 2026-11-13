"""策略介面。

策略只負責「看到 K 棒 → 產生訊號」，不碰下單、不碰資金、不碰風險。
實際下單、部位大小、停損停利都由交易引擎與 RiskManager 決定。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, Optional

from ..models import Bar, Position, Signal


class Strategy(ABC):
    name: str = "base"

    def __init__(self, params: Optional[Dict[str, Any]] = None):
        self.params: Dict[str, Any] = dict(params or {})
        self.view: Any = None

    @classmethod
    def default_params(cls) -> Dict[str, Any]:
        return {}

    @classmethod
    def default_grid(cls) -> Dict[str, Any]:
        """Walk-forward 預設參數網格；空 dict 代表不搜尋。"""
        return {}

    @abstractmethod
    def on_bar(self, bar: Bar, position: Optional[Position] = None) -> Optional[Signal]:
        """收到一根完成的 K 棒。

        `position` 為該標的目前的部位（可能為 None 或空手）。
        回傳 None 表示不動作。
        """
        raise NotImplementedError

    def on_fill(self, fill) -> None:
        """選擇性：成交後回呼（預設不做任何事）。"""
        return None

    def reset(self) -> None:
        """清空策略狀態（回測/換日可呼叫）。"""
        return None

    def set_view(self, view: Any) -> None:
        """由 engine 注入唯讀 MarketView；策略不應直接依賴 feed/DB。"""
        self.view = view

    def feature_config(self) -> Dict[str, Any]:
        """宣告需要的特徵與參數；預設不要求任何 feature。"""
        return {}

    def describe(self) -> str:
        return f"{self.name}{self.params}"
