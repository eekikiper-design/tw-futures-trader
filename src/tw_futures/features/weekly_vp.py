"""前一週 Volume Profile feature provider（PBD 週線過濾用）。"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from ..models import Bar
from ..strategy.volume_profile import VolumeProfile, build_volume_profile


class WeeklyVPProvider:
    name = "weekly_vp"

    def __init__(
        self,
        value_area_pct: float = 0.70,
        bins: int = 40,
        min_week_bars: int = 20,
    ):
        if not 0 < value_area_pct < 1:
            raise ValueError("value_area_pct 必須介於 0 與 1")
        self.value_area_pct = float(value_area_pct)
        self.bins = int(bins)
        self.min_week_bars = int(min_week_bars)
        self._week: Optional[Tuple[int, int]] = None
        self._week_bars: List[Bar] = []
        self._values: Dict[str, Optional[VolumeProfile]] = {}

    def update(self, bar: Bar) -> None:
        iso = bar.ts.isocalendar()
        week = (iso[0], iso[1])
        if self._week != week:
            if self._week is not None and len(self._week_bars) >= self.min_week_bars:
                profile = build_volume_profile(
                    self._week_bars,
                    value_area_pct=self.value_area_pct,
                    bins=self.bins,
                )
                if profile is not None:
                    self._values[bar.symbol] = profile
            self._week = week
            self._week_bars = []
        self._week_bars.append(bar)
        if len(self._week_bars) > 1000:
            self._week_bars = self._week_bars[-1000:]

    def get(self, symbol: str) -> Optional[VolumeProfile]:
        return self._values.get(symbol)

    def reset(self) -> None:
        self._week = None
        self._week_bars = []
        self._values.clear()
