"""早盤動能突破（Opening Range Breakout, ORB）。

對應使用者提供的結構：
- 勝率約 38–42%、平均盈虧比 2.3–2.5R
- 停損約 35 點、目標抱到 80 點以上
- 需過濾盤整日假突破

實作：
1. 08:45–09:15 形成 opening range（OR high/low）
2. OR 完成後，收盤突破 OR high → 做多；跌破 OR low → 做空
3. 固定停損點數（預設 35 點），停利 = 停損 × RR（預設 2.4）
4. 過濾：OR 寬度需介於 min_or_atr ~ max_or_atr 倍 ATR
5. 每日最多一筆，11:30 後不再進場
"""

from __future__ import annotations

from datetime import datetime, time
from typing import Any, Dict, Optional

from ..models import Bar, Position, Signal
from .base import Strategy
from .indicators import ATR

DAY_START_MINUTES = 8 * 60 + 45
OR_MINUTES = 30


class OpeningRangeBreakoutStrategy(Strategy):
    name = "opening_range_breakout"

    @classmethod
    def default_params(cls) -> Dict[str, Any]:
        return {
            "stop_points": 35.0,
            "rr": 2.4,
            "or_minutes": 30,
            "breakout_buffer_atr": 0.0,
            "min_or_atr": 0.30,
            "max_or_atr": 3.0,
            "atr_period": 14,
            "entry_cutoff": "11:30",
            "allow_short": True,
        }

    @classmethod
    def default_grid(cls) -> Dict[str, Any]:
        return {
            "rr": [2.0, 2.4, 2.8],
            "min_or_atr": [0.0, 0.3, 0.6],
        }

    def __init__(self, params: Optional[Dict[str, Any]] = None):
        merged = self.default_params()
        merged.update(params or {})
        super().__init__(merged)
        self.stop_points = float(self.params["stop_points"])
        self.rr = float(self.params["rr"])
        self.or_minutes = int(self.params["or_minutes"])
        self.breakout_buffer_atr = float(self.params["breakout_buffer_atr"])
        self.min_or_atr = float(self.params["min_or_atr"])
        self.max_or_atr = float(self.params["max_or_atr"])
        self.atr_period = int(self.params["atr_period"])
        self.allow_short = bool(self.params["allow_short"])
        hour, minute = str(self.params["entry_cutoff"]).split(":")
        self.entry_cutoff = time(int(hour), int(minute))
        if self.stop_points <= 0 or self.rr <= 0:
            raise ValueError("stop_points 與 rr 必須 > 0")
        if self.or_minutes <= 0:
            raise ValueError("or_minutes 必須 > 0")
        self._states: Dict[str, Dict[str, Any]] = {}

    def reset(self) -> None:
        self._states.clear()

    def feature_config(self) -> Dict[str, Any]:
        return {
            "atr": {"period": self.atr_period},
            "opening_range": {"or_minutes": self.or_minutes},
        }

    def _state(self, symbol: str) -> Dict[str, Any]:
        state = self._states.get(symbol)
        if state is None:
            state = {
                "day": None,
                "or_high": None,
                "or_low": None,
                "or_done": False,
                "traded": False,
                "atr": ATR(self.atr_period),
            }
            self._states[symbol] = state
        return state

    def on_bar(self, bar: Bar, position: Optional[Position] = None) -> Optional[Signal]:
        state = self._state(bar.symbol)
        atr = state["atr"].update(bar.high, bar.low, bar.close)

        day = bar.ts.date()
        if state["day"] != day:
            state["day"] = day
            state["or_high"] = float(bar.high)
            state["or_low"] = float(bar.low)
            state["or_done"] = False
            state["traded"] = False

        if position is not None and position.qty != 0:
            return None

        minutes = bar.ts.hour * 60 + bar.ts.minute
        in_or = minutes < DAY_START_MINUTES + self.or_minutes
        if in_or:
            state["or_high"] = max(state["or_high"], float(bar.high))
            state["or_low"] = min(state["or_low"], float(bar.low))
            return None

        if not state["or_done"]:
            shared = self.view.opening_range(bar.symbol) if self.view is not None else None
            if shared is not None:
                state["or_high"] = shared.high
                state["or_low"] = shared.low
            state["or_done"] = True

        if state["traded"] or bar.ts.time() > self.entry_cutoff:
            return None
        if state["or_high"] is None or state["or_low"] is None:
            return None

        or_width = state["or_high"] - state["or_low"]
        if atr is not None and atr > 0:
            if or_width < self.min_or_atr * atr or or_width > self.max_or_atr * atr:
                return None

        buffer = (atr or 0.0) * self.breakout_buffer_atr
        side: Optional[str] = None
        if bar.close > state["or_high"] + buffer:
            side = "buy"
        elif self.allow_short and bar.close < state["or_low"] - buffer:
            side = "sell"
        if side is None:
            return None

        state["traded"] = True
        return Signal(
            symbol=bar.symbol,
            action=side,
            reason=f"ORB 突破（OR {state['or_low']:.0f}–{state['or_high']:.0f}）",
            stop_distance=self.stop_points,
            take_profit_distance=self.stop_points * self.rr,
        )
