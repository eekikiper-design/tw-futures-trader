"""第二個範例策略：布林通道均值回歸。

與 `ma_cross`（趨勢跟隨）的邏輯相反，適合用來驗證：
- 多策略組合能不能降低相關性與回撤
- walk-forward 是否真的能區分不同策略家族

規則（預設只做多，可開啟 allow_short）：
- 收盤價跌破下軌（SMA - k×標準差）→ 買進（超賣反彈）
- 收盤價回到中軌（SMA）→ 平倉
- 停損 = ATR × atr_stop_mult
- take_profit_rr > 0 時另外設停利；預設 0（讓中軌出場負責獲利了結）
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from ..models import Bar, Position, Signal
from .base import Strategy
from .indicators import ATR, SMA, RollingStd


class MeanReversionStrategy(Strategy):
    name = "mean_reversion"

    @classmethod
    def default_params(cls) -> Dict[str, Any]:
        return {
            "period": 20,
            "num_std": 2.0,
            "atr_period": 14,
            "atr_stop_mult": 2.0,
            "take_profit_rr": 0.0,
            "allow_short": False,
            "min_bars": 0,
        }

    @classmethod
    def default_grid(cls) -> Dict[str, Any]:
        return {"period": [10, 20, 30], "num_std": [1.5, 2.0, 2.5]}

    def __init__(self, params: Optional[Dict[str, Any]] = None):
        merged = self.default_params()
        merged.update(params or {})
        super().__init__(merged)

        self.period = int(self.params["period"])
        self.num_std = float(self.params["num_std"])
        self.atr_period = int(self.params["atr_period"])
        self.atr_stop_mult = float(self.params["atr_stop_mult"])
        self.take_profit_rr = float(self.params["take_profit_rr"])
        self.allow_short = bool(self.params["allow_short"])
        default_min = max(self.period, self.atr_period) + 2
        self.min_bars = int(self.params.get("min_bars") or default_min)

        if self.period <= 1:
            raise ValueError("period 必須 > 1")
        if self.num_std <= 0:
            raise ValueError("num_std 必須 > 0")
        if self.atr_stop_mult <= 0:
            raise ValueError("atr_stop_mult 必須 > 0")

        self._states: Dict[str, Dict[str, Any]] = {}

    def reset(self) -> None:
        self._states.clear()

    def feature_config(self) -> Dict[str, Any]:
        return {
            "atr": {"period": self.atr_period},
            "bollinger": {"period": self.period, "num_std": self.num_std},
        }

    def _state(self, symbol: str) -> Dict[str, Any]:
        state = self._states.get(symbol)
        if state is None:
            state = {
                "sma": SMA(self.period),
                "std": RollingStd(self.period),
                "atr": ATR(self.atr_period),
                "bars": 0,
            }
            self._states[symbol] = state
        return state

    def on_bar(self, bar: Bar, position: Optional[Position] = None) -> Optional[Signal]:
        state = self._state(bar.symbol)
        state["bars"] += 1

        internal_sma = state["sma"].update(bar.close)
        internal_std = state["std"].update(bar.close)
        internal_atr = state["atr"].update(bar.high, bar.low, bar.close)

        sma = internal_sma
        std = internal_std
        upper = None
        lower = None
        if self.view is not None:
            bands = self.view.bollinger(bar.symbol)
            if bands is not None:
                sma = bands.mid
                std = bands.std
                upper = bands.upper
                lower = bands.lower
        if upper is None and sma is not None and std is not None:
            upper = sma + self.num_std * std
            lower = sma - self.num_std * std

        atr = self.view.atr(bar.symbol) if self.view is not None else None
        if atr is None:
            atr = internal_atr

        if (
            state["bars"] < self.min_bars
            or sma is None
            or std is None
            or atr is None
            or std <= 0
            or upper is None
            or lower is None
        ):
            return None
        flat = position is None or position.qty == 0
        stop_distance = atr * self.atr_stop_mult
        tp_distance = (
            stop_distance * self.take_profit_rr if self.take_profit_rr > 0 else None
        )

        if flat:
            if bar.close < lower:
                return Signal(
                    symbol=bar.symbol,
                    action="buy",
                    reason=f"跌破布林下軌（{bar.close:.2f} < {lower:.2f}）",
                    stop_distance=stop_distance,
                    take_profit_distance=tp_distance,
                )
            if self.allow_short and bar.close > upper:
                return Signal(
                    symbol=bar.symbol,
                    action="sell",
                    reason=f"突破布林上軌（{bar.close:.2f} > {upper:.2f}）",
                    stop_distance=stop_distance,
                    take_profit_distance=tp_distance,
                )
            return None

        if position.is_long and bar.close >= sma:
            return Signal(
                symbol=bar.symbol,
                action="exit",
                reason="回到布林中軌（均值回歸出場）",
            )
        if position.is_short and bar.close <= sma:
            return Signal(
                symbol=bar.symbol,
                action="exit",
                reason="回到布林中軌（均值回歸回補）",
            )
        return None
