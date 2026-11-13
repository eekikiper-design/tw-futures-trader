"""Opening range feature provider（08:45 起算 N 分鐘）。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Dict, Optional

from ..models import Bar

DAY_START_MINUTES = 8 * 60 + 45


@dataclass(frozen=True)
class OpeningRange:
    day: date
    high: float
    low: float
    width: float
    bars: int
    minutes: int


class OpeningRangeProvider:
    name = "opening_range"

    def __init__(self, or_minutes: int = 30, day_start_minutes: int = DAY_START_MINUTES):
        if or_minutes <= 0:
            raise ValueError("or_minutes 必須 > 0")
        self.or_minutes = int(or_minutes)
        self.day_start_minutes = int(day_start_minutes)
        self._day: Optional[date] = None
        self._high: Optional[float] = None
        self._low: Optional[float] = None
        self._bars = 0
        self._done = False
        self._values: Dict[str, Optional[OpeningRange]] = {}

    def update(self, bar: Bar) -> None:
        day = bar.ts.date()
        minutes = bar.ts.hour * 60 + bar.ts.minute
        if self._day != day:
            self._day = day
            self._high = float(bar.high)
            self._low = float(bar.low)
            self._bars = 0
            self._done = False
            self._values[bar.symbol] = None

        if self._done:
            return

        if minutes < self.day_start_minutes + self.or_minutes:
            if self._bars > 0:
                self._high = max(float(self._high), float(bar.high))
                self._low = min(float(self._low), float(bar.low))
            self._bars += 1
            return

        if self._high is None or self._low is None:
            return
        self._done = True
        self._values[bar.symbol] = OpeningRange(
            day=day,
            high=float(self._high),
            low=float(self._low),
            width=float(self._high) - float(self._low),
            bars=self._bars,
            minutes=self.or_minutes,
        )

    def get(self, symbol: str) -> Optional[OpeningRange]:
        return self._values.get(symbol)

    def reset(self) -> None:
        self._day = None
        self._high = None
        self._low = None
        self._bars = 0
        self._done = False
        self._values.clear()
