"""停損 / RR overlay（Phase 1）。

用途：**不改進場訊號**，只把策略原本的停損距離換成：
- atr   : k × ATR
- swing : 最近 N 根低/高點 ± buffer
- va    : 前一日 Volume Profile 的 VAL / VAH ± buffer
- strategy : 保留原策略停損

並可強制 take_profit_distance = stop_distance × rr。

這樣可以把「進場」與「停損/RR」分開研究，避免一次改太多東西。
"""

from __future__ import annotations

from collections import deque
from dataclasses import replace
from typing import Any, Deque, Dict, Optional

from ..models import Bar, Position, Signal
from .base import Strategy
from .indicators import ATR
from .volume_profile import build_volume_profile

DAY_START_MINUTES = 8 * 60 + 45


class StopOverlayStrategy(Strategy):
    def __init__(
        self,
        base: Strategy,
        stop_mode: str = "atr",
        stop_atr: float = 2.0,
        swing_bars: int = 20,
        buffer_atr: float = 0.25,
        rr: Optional[float] = None,
        atr_period: int = 14,
    ):
        super().__init__({})
        if stop_mode not in ("strategy", "atr", "swing", "va"):
            raise ValueError("stop_mode 必須是 strategy / atr / swing / va")
        if stop_atr <= 0:
            raise ValueError("stop_atr 必須 > 0")
        if swing_bars < 2:
            raise ValueError("swing_bars 必須 >= 2")
        if rr is not None and rr <= 0:
            raise ValueError("rr 必須 > 0")
        self.base = base
        self.name = f"{base.name}+stop:{stop_mode}"
        self.stop_mode = stop_mode
        self.stop_atr = float(stop_atr)
        self.swing_bars = int(swing_bars)
        self.buffer_atr = float(buffer_atr)
        self.rr = rr
        self.atr_period = int(atr_period)
        self._states: Dict[str, Dict[str, Any]] = {}

    def reset(self) -> None:
        self.base.reset()
        self._states.clear()

    def set_view(self, view) -> None:
        super().set_view(view)
        self.base.set_view(view)

    def feature_config(self) -> Dict[str, Any]:
        return self.base.feature_config()

    def _state(self, symbol: str) -> Dict[str, Any]:
        state = self._states.get(symbol)
        if state is None:
            state = {
                "atr": ATR(self.atr_period),
                "bars": deque(maxlen=max(self.swing_bars + 2, 100)),
                "day": None,
                "day_bars": [],
                "prev_profile": None,
            }
            self._states[symbol] = state
        return state

    def _update_state(self, state: Dict[str, Any], bar: Bar) -> Optional[float]:
        atr = state["atr"].update(bar.high, bar.low, bar.close)
        state["bars"].append(bar)

        day = bar.ts.date()
        if state["day"] != day:
            if state["day"] is not None and state["day_bars"]:
                profile = build_volume_profile(
                    state["day_bars"], value_area_pct=0.70, bins=40
                )
                if profile is not None:
                    state["prev_profile"] = profile
            state["day"] = day
            state["day_bars"] = []
        state["day_bars"].append(bar)
        return atr

    def _stop_distance(
        self, state: Dict[str, Any], bar: Bar, signal: Signal, atr: Optional[float]
    ) -> Optional[float]:
        if self.stop_mode == "strategy":
            return signal.stop_distance

        if self.stop_mode == "atr":
            if atr is None or atr <= 0:
                return None
            return self.stop_atr * atr

        buffer = (atr or 0.0) * self.buffer_atr
        if self.stop_mode == "swing":
            bars = list(state["bars"])[-self.swing_bars:]
            if len(bars) < 2:
                return None
            if signal.action == "buy":
                return float(bar.close) - (min(float(item.low) for item in bars) - buffer)
            return (max(float(item.high) for item in bars) + buffer) - float(bar.close)

        # va
        profile = state.get("prev_profile")
        if profile is None:
            return None
        if signal.action == "buy":
            return float(bar.close) - (profile.val - buffer)
        return (profile.vah + buffer) - float(bar.close)

    def on_bar(self, bar: Bar, position: Optional[Position] = None) -> Optional[Signal]:
        signal = self.base.on_bar(bar, position)
        state = self._state(bar.symbol)
        atr = self._update_state(state, bar)

        if signal is None or signal.action not in ("buy", "sell"):
            return signal

        stop_distance = self._stop_distance(state, bar, signal, atr)
        if stop_distance is None or stop_distance <= 0:
            return None

        take_profit_distance = signal.take_profit_distance
        if self.rr is not None:
            take_profit_distance = stop_distance * self.rr

        return replace(
            signal,
            stop_distance=stop_distance,
            take_profit_distance=take_profit_distance,
            stop_price=None,
            take_profit_price=None,
        )
