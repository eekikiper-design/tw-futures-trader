"""Bollinger Bands feature provider（第二個 shared feature）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional

from ..models import Bar
from ..strategy.indicators import SMA, RollingStd


@dataclass(frozen=True)
class BollingerBands:
    mid: float
    upper: float
    lower: float
    std: float
    num_std: float


class BollingerProvider:
    name = "bollinger"

    def __init__(self, period: int = 20, num_std: float = 2.0):
        if period <= 1:
            raise ValueError("Bollinger period 必須 > 1")
        if num_std <= 0:
            raise ValueError("Bollinger num_std 必須 > 0")
        self.period = int(period)
        self.num_std = float(num_std)
        self._sma: Dict[str, SMA] = {}
        self._std: Dict[str, RollingStd] = {}
        self._values: Dict[str, Optional[BollingerBands]] = {}

    def update(self, bar: Bar) -> None:
        sma = self._sma.get(bar.symbol)
        std = self._std.get(bar.symbol)
        if sma is None:
            sma = SMA(self.period)
            std = RollingStd(self.period)
            self._sma[bar.symbol] = sma
            self._std[bar.symbol] = std
        mid = sma.update(bar.close)
        deviation = std.update(bar.close)
        if mid is None or deviation is None:
            self._values[bar.symbol] = None
            return
        self._values[bar.symbol] = BollingerBands(
            mid=mid,
            upper=mid + self.num_std * deviation,
            lower=mid - self.num_std * deviation,
            std=deviation,
            num_std=self.num_std,
        )

    def get(self, symbol: str) -> Optional[BollingerBands]:
        return self._values.get(symbol)

    def reset(self) -> None:
        self._sma.clear()
        self._std.clear()
        self._values.clear()
