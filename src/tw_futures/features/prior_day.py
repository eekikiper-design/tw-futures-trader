"""前一日 Volume Profile 價值區（prior-day VA）feature provider。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Dict, List, Optional

from ..models import Bar
from ..strategy.volume_profile import build_volume_profile


@dataclass(frozen=True)
class PriorDayValueArea:
    day: date
    vah: float
    val: float
    poc: float
    high: float
    low: float
    bars: int


class PriorDayVAProvider:
    name = "prior_day_va"

    def __init__(
        self,
        value_area_pct: float = 0.70,
        bins: int = 40,
        min_prior_bars: int = 20,
    ):
        if not 0 < value_area_pct < 1:
            raise ValueError("value_area_pct 必須介於 0 與 1")
        self.value_area_pct = float(value_area_pct)
        self.bins = int(bins)
        self.min_prior_bars = int(min_prior_bars)
        self._day: Optional[date] = None
        self._bars: List[Bar] = []
        self._values: Dict[str, Optional[PriorDayValueArea]] = {}

    def update(self, bar: Bar) -> None:
        day = bar.ts.date()
        if self._day != day:
            if self._day is not None and len(self._bars) >= self.min_prior_bars:
                profile = build_volume_profile(
                    self._bars,
                    value_area_pct=self.value_area_pct,
                    bins=self.bins,
                )
                if profile is not None:
                    self._values[bar.symbol] = PriorDayValueArea(
                        day=self._day,
                        vah=profile.vah,
                        val=profile.val,
                        poc=profile.poc,
                        high=profile.high,
                        low=profile.low,
                        bars=len(self._bars),
                    )
            self._day = day
            self._bars = []
        self._bars.append(bar)

    def get(self, symbol: str) -> Optional[PriorDayValueArea]:
        return self._values.get(symbol)

    def reset(self) -> None:
        self._day = None
        self._bars = []
        self._values.clear()
