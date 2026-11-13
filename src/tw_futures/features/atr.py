"""ATR feature provider（第一版）。"""

from __future__ import annotations

from typing import Any, Dict, Optional

from ..models import Bar
from ..strategy.indicators import ATR


class ATRProvider:
    name = "atr"

    def __init__(self, period: int = 14):
        if period <= 0:
            raise ValueError("ATR period 必須 > 0")
        self.period = int(period)
        self._values: Dict[str, Optional[float]] = {}
        self._indicators: Dict[str, ATR] = {}

    def update(self, bar: Bar) -> None:
        indicator = self._indicators.get(bar.symbol)
        if indicator is None:
            indicator = ATR(self.period)
            self._indicators[bar.symbol] = indicator
        self._values[bar.symbol] = indicator.update(bar.high, bar.low, bar.close)

    def get(self, symbol: str) -> Optional[float]:
        return self._values.get(symbol)

    def reset(self) -> None:
        self._values.clear()
        self._indicators.clear()
