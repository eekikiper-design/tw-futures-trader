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


class EMA:
    """指數移動平均。"""

    def __init__(self, period: int):
        if period <= 0:
            raise ValueError("period 必須 > 0")
        self.period = int(period)
        self._alpha = 2.0 / (self.period + 1.0)
        self._value: Optional[float] = None

    def update(self, value: float) -> Optional[float]:
        value = float(value)
        if self._value is None:
            self._value = value
        else:
            self._value = self._alpha * value + (1.0 - self._alpha) * self._value
        return self._value

    @property
    def ready(self) -> bool:
        return self._value is not None


class RSI:
    """Wilder RSI。"""

    def __init__(self, period: int = 14):
        if period <= 1:
            raise ValueError("period 必須 > 1")
        self.period = int(period)
        self._prev_close: Optional[float] = None
        self._gains: Deque[float] = deque(maxlen=self.period)
        self._losses: Deque[float] = deque(maxlen=self.period)
        self._avg_gain: Optional[float] = None
        self._avg_loss: Optional[float] = None
        self._count = 0

    def update(self, close: float) -> Optional[float]:
        close = float(close)
        if self._prev_close is None:
            self._prev_close = close
            return None
        change = close - self._prev_close
        self._prev_close = close
        gain = max(change, 0.0)
        loss = max(-change, 0.0)

        if self._avg_gain is None:
            self._gains.append(gain)
            self._losses.append(loss)
            self._count += 1
            if len(self._gains) < self.period:
                return None
            self._avg_gain = sum(self._gains) / self.period
            self._avg_loss = sum(self._losses) / self.period
        else:
            self._avg_gain = (self._avg_gain * (self.period - 1) + gain) / self.period
            self._avg_loss = (self._avg_loss * (self.period - 1) + loss) / self.period
        if self._avg_loss == 0:
            return 100.0
        rs = self._avg_gain / self._avg_loss
        return 100.0 - 100.0 / (1.0 + rs)

    @property
    def ready(self) -> bool:
        return self._avg_gain is not None


class KD:
    """Stochastic KD（RSV 的 smooth 期平滑）。"""

    def __init__(self, period: int = 9, smooth: int = 3):
        if period <= 1:
            raise ValueError("period 必須 > 1")
        if smooth <= 1:
            raise ValueError("smooth 必須 > 1")
        self.period = int(period)
        self.smooth = int(smooth)
        self._highs: Deque[float] = deque(maxlen=period)
        self._lows: Deque[float] = deque(maxlen=period)
        self._k: Optional[float] = None
        self._d: Optional[float] = None

    def update(self, high: float, low: float, close: float):
        self._highs.append(float(high))
        self._lows.append(float(low))
        if len(self._highs) < self.period:
            return None
        highest = max(self._highs)
        lowest = min(self._lows)
        rsv = 50.0 if highest == lowest else (float(close) - lowest) / (highest - lowest) * 100.0
        if self._k is None:
            self._k = 50.0
            self._d = 50.0
        self._k = ((self.smooth - 1) * self._k + rsv) / self.smooth
        self._d = ((self.smooth - 1) * self._d + self._k) / self.smooth
        return self._k, self._d

    @property
    def ready(self) -> bool:
        return self._k is not None


class MACD:
    """MACD(fast, slow, signal)。"""

    def __init__(self, fast: int = 12, slow: int = 26, signal: int = 9):
        if fast <= 0 or slow <= 0 or signal <= 0:
            raise ValueError("MACD 參數必須 > 0")
        if fast >= slow:
            raise ValueError("fast 必須小於 slow")
        self.fast = int(fast)
        self.slow = int(slow)
        self.signal = int(signal)
        self._fast = EMA(fast)
        self._slow = EMA(slow)
        self._signal = EMA(signal)
        self._count = 0

    def update(self, close: float):
        self._count += 1
        fast = self._fast.update(close)
        slow = self._slow.update(close)
        if fast is None or slow is None or self._count < self.slow:
            return None
        macd = fast - slow
        signal = self._signal.update(macd)
        if signal is None:
            return None
        return macd, signal, macd - signal

    @property
    def ready(self) -> bool:
        return self._count >= self.slow and self._signal.ready
