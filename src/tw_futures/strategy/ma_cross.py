"""範例策略：雙均線交叉 + ATR 動態停損。

規則（只做多，可設定 allow_short）：
- 快線由下往上穿越慢線 → 買進。
- 快線由上往下穿越慢線 → 平倉（allow_short=true 時反向做空）。
- 停損距離 = ATR × atr_stop_mult；停利距離 = 停損距離 × take_profit_rr。

訊號只包含「方向 + 風險距離」，實際成交價、口數、保證金檢查由引擎負責。
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from ..models import Bar, Position, Signal
from .base import Strategy
from .indicators import ATR, SMA, crossed_above, crossed_below


class MACrossStrategy(Strategy):
    name = "ma_cross"

    @classmethod
    def default_params(cls) -> Dict[str, Any]:
        return {
            "fast": 10,
            "slow": 30,
            "atr_period": 14,
            "atr_stop_mult": 2.0,
            "take_profit_rr": 2.0,
            "allow_short": False,
            "min_bars": 0,
        }

    @classmethod
    def default_grid(cls) -> Dict[str, Any]:
        return {"fast": [5, 10, 20], "slow": [20, 30, 60]}

    def __init__(self, params: Optional[Dict[str, Any]] = None):
        merged = self.default_params()
        merged.update(params or {})
        super().__init__(merged)

        self.fast_period = int(self.params["fast"])
        self.slow_period = int(self.params["slow"])
        self.atr_period = int(self.params["atr_period"])
        self.atr_stop_mult = float(self.params["atr_stop_mult"])
        self.take_profit_rr = float(self.params["take_profit_rr"])
        self.allow_short = bool(self.params["allow_short"])
        default_min = max(self.slow_period, self.atr_period) + 2
        self.min_bars = int(self.params.get("min_bars") or default_min)

        if self.fast_period >= self.slow_period:
            raise ValueError("fast 必須小於 slow")
        if self.atr_stop_mult <= 0:
            raise ValueError("atr_stop_mult 必須 > 0")

        self._states: Dict[str, Dict[str, Any]] = {}

    def reset(self) -> None:
        self._states.clear()

    def feature_config(self) -> Dict[str, Any]:
        return {"atr": {"period": self.atr_period}}

    def _state(self, symbol: str) -> Dict[str, Any]:
        state = self._states.get(symbol)
        if state is None:
            state = {
                "fast": SMA(self.fast_period),
                "slow": SMA(self.slow_period),
                "atr": ATR(self.atr_period),
                "prev_fast": None,
                "prev_slow": None,
                "bars": 0,
            }
            self._states[symbol] = state
        return state

    def on_bar(self, bar: Bar, position: Optional[Position] = None) -> Optional[Signal]:
        state = self._state(bar.symbol)
        state["bars"] += 1

        fast = state["fast"].update(bar.close)
        slow = state["slow"].update(bar.close)
        # 保留 internal ATR 作為 fallback；engine 有 FeatureStore 時優先使用 shared ATR
        internal_atr = state["atr"].update(bar.high, bar.low, bar.close)
        atr = self.view.atr(bar.symbol) if self.view is not None else None
        if atr is None:
            atr = internal_atr

        signal: Optional[Signal] = None
        if (
            state["bars"] >= self.min_bars
            and fast is not None
            and slow is not None
            and atr is not None
            and state["prev_fast"] is not None
            and state["prev_slow"] is not None
        ):
            cross_up = crossed_above(state["prev_fast"], state["prev_slow"], fast, slow)
            cross_down = crossed_below(state["prev_fast"], state["prev_slow"], fast, slow)

            flat = position is None or position.qty == 0
            stop_distance = atr * self.atr_stop_mult

            if flat:
                if cross_up:
                    signal = Signal(
                        symbol=bar.symbol,
                        action="buy",
                        reason=f"MA{self.fast_period} 上穿 MA{self.slow_period}",
                        stop_distance=stop_distance,
                        take_profit_distance=stop_distance * self.take_profit_rr,
                    )
                elif self.allow_short and cross_down:
                    signal = Signal(
                        symbol=bar.symbol,
                        action="sell",
                        reason=f"MA{self.fast_period} 下穿 MA{self.slow_period}",
                        stop_distance=stop_distance,
                        take_profit_distance=stop_distance * self.take_profit_rr,
                    )
            else:
                if position.is_long and cross_down:
                    signal = Signal(
                        symbol=bar.symbol,
                        action="exit",
                        reason=f"MA{self.fast_period} 下穿 MA{self.slow_period}（多單出場）",
                    )
                elif position.is_short and cross_up:
                    signal = Signal(
                        symbol=bar.symbol,
                        action="exit",
                        reason=f"MA{self.fast_period} 上穿 MA{self.slow_period}（空單回補）",
                    )

        if fast is not None:
            state["prev_fast"] = fast
        if slow is not None:
            state["prev_slow"] = slow
        return signal
