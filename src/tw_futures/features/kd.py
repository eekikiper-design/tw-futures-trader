"""Stochastic KD feature provider。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional

from ..models import Bar
from ..strategy.indicators import KD


@dataclass(frozen=True)
class KDValue:
    k: float
    d: float


class KDProvider:
    name = "kd"

    def __init__(self, period: int = 9, smooth: int = 3):
        if period <= 1 or smooth <= 1:
            raise ValueError("KD period/smooth 必須 > 1")
        self.period = int(period)
        self.smooth = int(smooth)
        self._indicators: Dict[str, KD] = {}
        self._values: Dict[str, Optional[KDValue]] = {}

    def update(self, bar: Bar) -> None:
        indicator = self._indicators.get(bar.symbol)
        if indicator is None:
            indicator = KD(self.period, self.smooth)
            self._indicators[bar.symbol] = indicator
        result = indicator.update(bar.high, bar.low, bar.close)
        self._values[bar.symbol] = KDValue(*result) if result is not None else None

    def get(self, symbol: str) -> Optional[KDValue]:
        return self._values.get(symbol)

    def reset(self) -> None:
        self._indicators.clear()
        self._values.clear()
