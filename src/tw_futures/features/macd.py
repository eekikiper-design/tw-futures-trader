"""MACD feature provider。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional

from ..models import Bar
from ..strategy.indicators import MACD


@dataclass(frozen=True)
class MACDValue:
    macd: float
    signal: float
    histogram: float


class MACDProvider:
    name = "macd"

    def __init__(self, fast: int = 12, slow: int = 26, signal: int = 9):
        if fast >= slow:
            raise ValueError("MACD fast 必須小於 slow")
        self.fast = int(fast)
        self.slow = int(slow)
        self.signal = int(signal)
        self._indicators: Dict[str, MACD] = {}
        self._values: Dict[str, Optional[MACDValue]] = {}

    def update(self, bar: Bar) -> None:
        indicator = self._indicators.get(bar.symbol)
        if indicator is None:
            indicator = MACD(self.fast, self.slow, self.signal)
            self._indicators[bar.symbol] = indicator
        result = indicator.update(bar.close)
        self._values[bar.symbol] = MACDValue(*result) if result is not None else None

    def get(self, symbol: str) -> Optional[MACDValue]:
        return self._values.get(symbol)

    def reset(self) -> None:
        self._indicators.clear()
        self._values.clear()
