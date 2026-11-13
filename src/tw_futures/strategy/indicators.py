"""技術指標（逐筆更新，不依賴 pandas rolling，方便即時盤中使用）。"""

from __future__ import annotations

from collections import deque
from typing import Deque, Optional


class SMA:
    """簡單移動平均。"""

    def __init__(self, period: int):
        if period <= 0:
            raise ValueError("period 必須 > 0")
        self.period = int(period)
        self._values: Deque[float] = deque(maxlen=self.period)
        self._sum = 0.0

    def update(self, value: float) -> Optional[float]:
        if len(self._values) == self.period:
            self._sum -= self._values[0]
        self._values.append(float(value))
        self._sum += float(value)
        if len(self._values) < self.period:
            return None
        return self._sum / self.period

    @property
    def ready(self) -> bool:
        return len(self._values) >= self.period


class ATR:
    """Wilder ATR。"""

    def __init__(self, period: int = 14):
        if period <= 0:
            raise ValueError("period 必須 > 0")
        self.period = int(period)
        self._prev_close: Optional[float] = None
        self._atr: Optional[float] = None
        self._count = 0

    def update(self, high: float, low: float, close: float) -> Optional[float]:
        high, low, close = float(high), float(low), float(close)
        if self._prev_close is None:
            tr = high - low
        else:
            tr = max(high - low, abs(high - self._prev_close), abs(low - self._prev_close))
        self._prev_close = close
        self._count += 1

        if self._atr is None:
            if self._count >= self.period:
                # 以第一段 TR 的簡單平均初始化（常見做法）
                self._atr = tr
            return None
        self._atr = (self._atr * (self.period - 1) + tr) / self.period
        return self._atr

    @property
    def ready(self) -> bool:
        return self._atr is not None


def crossed_above(prev_fast: float, prev_slow: float, fast: float, slow: float) -> bool:
    return prev_fast <= prev_slow and fast > slow


def crossed_below(prev_fast: float, prev_slow: float, fast: float, slow: float) -> bool:
    return prev_fast >= prev_slow and fast < slow


class RollingStd:
    """滾動標準差（用 E[x^2] - E[x]^2 計算，O(1) 更新）。"""

    def __init__(self, period: int):
        if period <= 1:
            raise ValueError("period 必須 > 1")
        self.period = int(period)
        self._values: Deque[float] = deque(maxlen=self.period)
        self._sum = 0.0
        self._sum_sq = 0.0

    def update(self, value: float) -> Optional[float]:
        value = float(value)
        if len(self._values) == self.period:
            oldest = self._values[0]
            self._sum -= oldest
            self._sum_sq -= oldest * oldest
        self._values.append(value)
        self._sum += value
        self._sum_sq += value * value
        if len(self._values) < self.period:
            return None
        mean = self._sum / self.period
        variance = max(self._sum_sq / self.period - mean * mean, 0.0)
        return variance ** 0.5
