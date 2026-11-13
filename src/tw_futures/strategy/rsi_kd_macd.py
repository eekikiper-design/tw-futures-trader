"""RSI / KD / MACD baseline 策略。

目的：用 FeatureStore 的 shared RSI/KD/MACD，建立一個可測試的 baseline，
不追求調參。支援兩種模式：

1. reversion（預設）：超賣反轉
   - RSI 由下往上穿越 oversold
   - KD 黃金交叉
   - MACD histogram 改善
   - 三者取 min_confirmations（預設 2）
   - 出場：RSI >= rsi_exit 或 K >= kd_overbought

2. momentum：動能突破
   - MACD histogram 由負轉正
   - RSI > 50
   - K > D
   - 三者同時成立
   - 出場：MACD histogram < 0

停損 = ATR × atr_stop_mult；停利 = 停損 × rr。
預設只做多；allow_short=True 時鏡像做空。
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from ..models import Bar, Position, Signal
from .base import Strategy
from .indicators import ATR, KD, MACD, RSI


class RSIKDMACDStrategy(Strategy):
    name = "rsi_kd_macd"

    @classmethod
    def default_params(cls) -> Dict[str, Any]:
        return {
            "mode": "reversion",
            "rsi_period": 14,
            "rsi_oversold": 30.0,
            "rsi_overbought": 70.0,
            "rsi_exit": 55.0,
            "kd_period": 9,
            "kd_smooth": 3,
            "kd_overbought": 80.0,
            "macd_fast": 12,
            "macd_slow": 26,
            "macd_signal": 9,
            "atr_period": 14,
            "atr_stop_mult": 2.0,
            "rr": 1.5,
            "min_confirmations": 2,
            "allow_short": False,
            "min_bars": 40,
        }

    @classmethod
    def default_grid(cls) -> Dict[str, Any]:
        return {
            "mode": ["reversion", "momentum"],
            "min_confirmations": [2, 3],
        }

    def __init__(self, params: Optional[Dict[str, Any]] = None):
        merged = self.default_params()
        merged.update(params or {})
        super().__init__(merged)
        self.mode = str(self.params["mode"])
        self.rsi_period = int(self.params["rsi_period"])
        self.rsi_oversold = float(self.params["rsi_oversold"])
        self.rsi_overbought = float(self.params["rsi_overbought"])
        self.rsi_exit = float(self.params["rsi_exit"])
        self.kd_period = int(self.params["kd_period"])
        self.kd_smooth = int(self.params["kd_smooth"])
        self.kd_overbought = float(self.params["kd_overbought"])
        self.macd_fast = int(self.params["macd_fast"])
        self.macd_slow = int(self.params["macd_slow"])
        self.macd_signal = int(self.params["macd_signal"])
        self.atr_period = int(self.params["atr_period"])
        self.atr_stop_mult = float(self.params["atr_stop_mult"])
        self.rr = float(self.params["rr"])
        self.min_confirmations = int(self.params["min_confirmations"])
        self.allow_short = bool(self.params["allow_short"])
        self.min_bars = int(self.params["min_bars"])
        if self.mode not in ("reversion", "momentum"):
            raise ValueError("mode 必須是 reversion 或 momentum")
        if self.rr <= 0:
            raise ValueError("rr 必須 > 0")
        self._states: Dict[str, Dict[str, Any]] = {}

    def reset(self) -> None:
        self._states.clear()

    def feature_config(self) -> Dict[str, Any]:
        return {
            "atr": {"period": self.atr_period},
            "rsi": {"period": self.rsi_period},
            "kd": {"period": self.kd_period, "smooth": self.kd_smooth},
            "macd": {
                "fast": self.macd_fast,
                "slow": self.macd_slow,
                "signal": self.macd_signal,
            },
        }

    def _state(self, symbol: str) -> Dict[str, Any]:
        state = self._states.get(symbol)
        if state is None:
            state = {
                "rsi": RSI(self.rsi_period),
                "kd": KD(self.kd_period, self.kd_smooth),
                "macd": MACD(self.macd_fast, self.macd_slow, self.macd_signal),
                "atr": ATR(self.atr_period),
                "bars": 0,
                "prev_rsi": None,
                "prev_k": None,
                "prev_d": None,
                "prev_hist": None,
            }
            self._states[symbol] = state
        return state

    def _values(self, bar: Bar, state: Dict[str, Any]):
        internal_rsi = state["rsi"].update(bar.close)
        internal_kd = state["kd"].update(bar.high, bar.low, bar.close)
        internal_macd = state["macd"].update(bar.close)
        internal_atr = state["atr"].update(bar.high, bar.low, bar.close)

        rsi = internal_rsi
        kd = internal_kd
        macd = internal_macd
        atr = internal_atr
        if self.view is not None:
            rsi = self.view.rsi(bar.symbol) or rsi
            kd = self.view.kd(bar.symbol) or kd
            macd = self.view.macd(bar.symbol) or macd
            atr = self.view.atr(bar.symbol) or atr
        return rsi, kd, macd, atr

    def _build_signal(self, bar: Bar, side: str, atr: float, reason: str) -> Signal:
        stop_distance = atr * self.atr_stop_mult
        return Signal(
            symbol=bar.symbol,
            action=side,
            reason=reason,
            stop_distance=stop_distance,
            take_profit_distance=stop_distance * self.rr,
        )

    def on_bar(self, bar: Bar, position: Optional[Position] = None) -> Optional[Signal]:
        state = self._state(bar.symbol)
        state["bars"] += 1
        rsi, kd, macd, atr = self._values(bar, state)

        if (
            state["bars"] < self.min_bars
            or rsi is None
            or kd is None
            or macd is None
            or atr is None
        ):
            return None

        if isinstance(kd, tuple):
            k, d = kd
        else:
            k, d = kd.k, kd.d
        hist = macd[2] if isinstance(macd, tuple) else macd.histogram
        prev_rsi = state["prev_rsi"]
        prev_k = state["prev_k"]
        prev_d = state["prev_d"]
        prev_hist = state["prev_hist"]

        signal: Optional[Signal] = None
        if position is not None and position.qty != 0:
            if position.is_long:
                if rsi >= self.rsi_exit or k >= self.kd_overbought:
                    signal = Signal(symbol=bar.symbol, action="exit", reason="RSI/KD 出場")
                elif self.mode == "momentum" and hist < 0:
                    signal = Signal(symbol=bar.symbol, action="exit", reason="MACD 動能轉弱")
            elif position.is_short:
                if rsi <= 100 - self.rsi_exit or k <= 100 - self.kd_overbought:
                    signal = Signal(symbol=bar.symbol, action="exit", reason="RSI/KD 出場")
                elif self.mode == "momentum" and hist > 0:
                    signal = Signal(symbol=bar.symbol, action="exit", reason="MACD 動能轉弱")
        else:
            if self.mode == "reversion":
                long_trigger = prev_rsi is not None and prev_rsi < self.rsi_oversold <= rsi
                short_trigger = prev_rsi is not None and prev_rsi > self.rsi_overbought >= rsi
                long_kd = prev_k is not None and prev_d is not None and prev_k <= prev_d and k > d
                short_kd = prev_k is not None and prev_d is not None and prev_k >= prev_d and k < d
                long_macd = prev_hist is not None and hist > prev_hist
                short_macd = prev_hist is not None and hist < prev_hist
                long_confirmations = sum([long_trigger, long_kd, long_macd])
                short_confirmations = sum([short_trigger, short_kd, short_macd])
                # RSI 觸發必須成立；再加 KD/MACD confirmation，避免沒有超賣也進場
                if long_trigger and long_confirmations >= self.min_confirmations:
                    signal = self._build_signal(bar, "buy", atr, "RSI 超賣 + KD/MACD 確認")
                elif self.allow_short and short_trigger and short_confirmations >= self.min_confirmations:
                    signal = self._build_signal(bar, "sell", atr, "RSI 超買 + KD/MACD 確認")
            else:
                if prev_hist is not None and prev_hist <= 0 < hist and rsi > 50 and k > d:
                    signal = self._build_signal(bar, "buy", atr, "MACD 轉正 + RSI/KD 多頭")
                elif self.allow_short and prev_hist is not None and prev_hist >= 0 > hist and rsi < 50 and k < d:
                    signal = self._build_signal(bar, "sell", atr, "MACD 轉負 + RSI/KD 空頭")

        state["prev_rsi"] = rsi
        state["prev_k"] = k
        state["prev_d"] = d
        state["prev_hist"] = hist
        return signal
