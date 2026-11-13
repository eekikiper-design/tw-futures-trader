"""RSI feature provider。"""

from __future__ import annotations

from typing import Dict, Optional

from ..models import Bar
from ..strategy.indicators import RSI


class RSIProvider:
    name = "rsi"

    def __init__(self, period: int = 14):
        if period <= 1:
            raise ValueError("RSI period 必須 > 1")
        self.period = int(period)
        self._indicators: Dict[str, RSI] = {}
        self._values: Dict[str, Optional[float]] = {}

    def update(self, bar: Bar) -> None:
        indicator = self._indicators.get(bar.symbol)
        if indicator is None:
            indicator = RSI(self.period)
            self._indicators[bar.symbol] = indicator
        self._values[bar.symbol] = indicator.update(bar.close)

    def get(self, symbol: str) -> Optional[float]:
        return self._values.get(symbol)

    def reset(self) -> None:
        self._indicators.clear()
        self._values.clear()
