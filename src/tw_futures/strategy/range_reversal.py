"""區間高低點反轉（Range Reversal）。

對應使用者提供的結構：
- 勝率約 58–62%、平均盈虧比 1.2–1.3R
- 停損約 30 點、目標 35–40 點
- 需搭配開盤振幅濾網；單邊大趨勢日不逆勢

實作：
1. 以前一交易日高/低點（PDH/PDL）為區間邊界
2. 價格突破 PDH 後又收回 PDH 之下 → 做空
   價格跌破 PDL 後又收回 PDL 之上 → 做多
3. 突破後最多觀察 N 根；若持續站上/站下超過 N 根，視為趨勢日，不再逆勢
4. 開盤 30 分鐘振幅 > max_or_atr × ATR 時，視為單邊日，整天不反轉
5. 固定停損 30 點、RR 1.25，每日最多一筆
"""

from __future__ import annotations

from datetime import time
from typing import Any, Dict, Optional

from ..models import Bar, Position, Signal
from .base import Strategy
from .indicators import ATR

DAY_START_MINUTES = 8 * 60 + 45
OR_MINUTES = 30


class RangeReversalStrategy(Strategy):
    name = "range_reversal"

    @classmethod
    def default_params(cls) -> Dict[str, Any]:
        return {
            "stop_points": 30.0,
            "rr": 1.25,
            "max_breakout_bars": 2,
            "max_or_atr": 2.0,
            "atr_period": 14,
            "entry_cutoff": "12:30",
            "allow_short": True,
        }

    @classmethod
    def default_grid(cls) -> Dict[str, Any]:
        return {
            "rr": [1.1, 1.25, 1.4],
            "max_breakout_bars": [1, 2, 3],
        }

    def __init__(self, params: Optional[Dict[str, Any]] = None):
        merged = self.default_params()
        merged.update(params or {})
        super().__init__(merged)
        self.stop_points = float(self.params["stop_points"])
        self.rr = float(self.params["rr"])
        self.max_breakout_bars = int(self.params["max_breakout_bars"])
        self.max_or_atr = float(self.params["max_or_atr"])
        self.atr_period = int(self.params["atr_period"])
        self.allow_short = bool(self.params["allow_short"])
        hour, minute = str(self.params["entry_cutoff"]).split(":")
        self.entry_cutoff = time(int(hour), int(minute))
        self._states: Dict[str, Dict[str, Any]] = {}

    def reset(self) -> None:
        self._states.clear()

    def feature_config(self) -> Dict[str, Any]:
        return {
            "atr": {"period": self.atr_period},
            "opening_range": {"or_minutes": 30},
        }

    def _state(self, symbol: str) -> Dict[str, Any]:
        state = self._states.get(symbol)
        if state is None:
            state = {
                "day": None,
                "prev_high": None,
                "prev_low": None,
                "day_high": None,
                "day_low": None,
                "or_high": None,
                "or_low": None,
                "or_done": False,
                "or_blocked": False,
                "traded": False,
                "state": None,
                "break_bars": 0,
                "atr": ATR(self.atr_period),
            }
            self._states[symbol] = state
        return state

    def on_bar(self, bar: Bar, position: Optional[Position] = None) -> Optional[Signal]:
        state = self._state(bar.symbol)
        atr = state["atr"].update(bar.high, bar.low, bar.close)

        day = bar.ts.date()
        if state["day"] != day:
            # 前一日的高低點
            if state["day_high"] is not None:
                state["prev_high"] = state["day_high"]
                state["prev_low"] = state["day_low"]
            state["day"] = day
            state["day_high"] = float(bar.high)
            state["day_low"] = float(bar.low)
            state["or_high"] = float(bar.high)
            state["or_low"] = float(bar.low)
            state["or_done"] = False
            state["or_blocked"] = False
            state["traded"] = False
            state["state"] = None
            state["break_bars"] = 0

        state["day_high"] = max(state["day_high"], float(bar.high))
        state["day_low"] = min(state["day_low"], float(bar.low))

        if position is not None and position.qty != 0:
            return None

        minutes = bar.ts.hour * 60 + bar.ts.minute
        if minutes < DAY_START_MINUTES + OR_MINUTES:
            state["or_high"] = max(state["or_high"], float(bar.high))
            state["or_low"] = min(state["or_low"], float(bar.low))
            return None

        if not state["or_done"]:
            shared = self.view.opening_range(bar.symbol) if self.view is not None else None
            if shared is not None:
                state["or_high"] = shared.high
                state["or_low"] = shared.low
            state["or_done"] = True
            or_width = state["or_high"] - state["or_low"]
            if atr is not None and atr > 0 and or_width > self.max_or_atr * atr:
                state["or_blocked"] = True

        if state["or_blocked"] or state["traded"] or bar.ts.time() > self.entry_cutoff:
            return None
        if state["prev_high"] is None or state["prev_low"] is None:
            return None

        prev_high = state["prev_high"]
        prev_low = state["prev_low"]
        close = float(bar.close)

        # 站上 PDH
        if close > prev_high:
            if state["state"] != "above":
                state["state"] = "above"
                state["break_bars"] = 0
            state["break_bars"] += 1
            if state["break_bars"] > self.max_breakout_bars:
                state["state"] = "trend_up"
            return None

        # 跌破 PDL
        if close < prev_low:
            if state["state"] != "below":
                state["state"] = "below"
                state["break_bars"] = 0
            state["break_bars"] += 1
            if state["break_bars"] > self.max_breakout_bars:
                state["state"] = "trend_down"
            return None

        # 突破 PDH 後收回 → 做空
        if state["state"] == "above" and close < prev_high:
            state["traded"] = True
            state["state"] = None
            return Signal(
                symbol=bar.symbol,
                action="sell",
                reason=f"PDH {prev_high:.0f} 假突破收回",
                stop_distance=self.stop_points,
                take_profit_distance=self.stop_points * self.rr,
            )

        # 跌破 PDL 後收回 → 做多
        if state["state"] == "below" and close > prev_low:
            state["traded"] = True
            state["state"] = None
            return Signal(
                symbol=bar.symbol,
                action="buy",
                reason=f"PDL {prev_low:.0f} 假跌破收回",
                stop_distance=self.stop_points,
                take_profit_distance=self.stop_points * self.rr,
            )

        return None
