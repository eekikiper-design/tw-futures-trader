"""Market Profile 80% 規則策略（Phase 1）。

規則（Jim Dalton 的 80% 規則）：
1. 用前一個交易日的 Volume Profile 計算 70% 價值區（VAH / VAL / POC）。
2. 今日開盤在價值區外（> VAH 或 < VAL）。
3. 價格重新進入價值區。
4. 在價值區內接受兩個 30 分鐘 TPO 期間（連續兩個 30 分桶收盤在 VA 內）。
5. 反向進場：
   - 開高於 VAH 後跌回 VA → 做空，目標 VAL / POC。
   - 開低於 VAL 後漲回 VA → 做多，目標 VAH / POC。
6. 停損放在當日極值外（空單：當日高點上方；多單：當日低點下方）。

Phase 1 簡化：
- 用 Volume Profile 近似 TPO Profile（1 分/5 分 K 的成交量分佈）。
- 確認期間用 30 分桶；資料週期建議 5 分 K。
- 不做分批出場；每日收盤由引擎平倉。
- 目標可選 opposite（對側 VA）或 poc。

參數：
    period_minutes=30           TPO 確認期間
    confirmation_periods=2      需要連續幾個期間
    value_area_pct=0.70
    atr_period=14
    stop_buffer_atr=0.25        停損緩衝（ATR 倍數）
    target_mode="opposite"      opposite / poc
    entry_cutoff="12:30"        之後不再進場
    min_prior_bars=20           前日至少幾根 K 棒才算 VA
"""

from __future__ import annotations

from collections import deque
from datetime import date, datetime, time
from typing import Any, Deque, Dict, Optional

from ..models import Bar, Position, Signal
from .base import Strategy
from .indicators import ATR
from .volume_profile import VolumeProfile, build_volume_profile

DAY_START_MINUTES = 8 * 60 + 45  # 08:45


class MarketProfile80Strategy(Strategy):
    name = "market_profile_80"

    @classmethod
    def default_params(cls) -> Dict[str, Any]:
        return {
            "period_minutes": 30,
            "confirmation_periods": 2,
            "value_area_pct": 0.70,
            "atr_period": 14,
            "stop_buffer_atr": 0.25,
            "min_target_atr": 0.25,
            "target_mode": "opposite",
            "entry_cutoff": "12:30",
            "min_prior_bars": 20,
        }

    @classmethod
    def default_grid(cls) -> Dict[str, Any]:
        return {
            "confirmation_periods": [1, 2],
            "target_mode": ["opposite", "poc"],
        }

    def __init__(self, params: Optional[Dict[str, Any]] = None):
        merged = self.default_params()
        merged.update(params or {})
        super().__init__(merged)

        self.period_minutes = int(self.params["period_minutes"])
        self.confirmation_periods = int(self.params["confirmation_periods"])
        self.value_area_pct = float(self.params["value_area_pct"])
        self.atr_period = int(self.params["atr_period"])
        self.stop_buffer_atr = float(self.params["stop_buffer_atr"])
        self.min_target_atr = float(self.params["min_target_atr"])
        self.target_mode = str(self.params["target_mode"])
        self.min_prior_bars = int(self.params["min_prior_bars"])
        cutoff = str(self.params["entry_cutoff"])
        hour, minute = cutoff.split(":")
        self.entry_cutoff = time(int(hour), int(minute))

        if self.period_minutes <= 0:
            raise ValueError("period_minutes 必須 > 0")
        if self.confirmation_periods < 1:
            raise ValueError("confirmation_periods 必須 >= 1")
        if self.target_mode not in ("opposite", "poc"):
            raise ValueError("target_mode 必須是 opposite 或 poc")

        self._states: Dict[str, Dict[str, Any]] = {}

    def reset(self) -> None:
        self._states.clear()

    def feature_config(self) -> Dict[str, Any]:
        return {
            "atr": {"period": self.atr_period},
            "prior_day_va": {
                "value_area_pct": self.value_area_pct,
                "bins": 40,
                "min_prior_bars": self.min_prior_bars,
            },
        }

    # ------------------------------------------------------------------
    def _state(self, symbol: str) -> Dict[str, Any]:
        state = self._states.get(symbol)
        if state is None:
            state = {
                "atr": ATR(self.atr_period),
                "day": None,
                "day_bars": [],
                "prev_profile": None,
                "setup": None,
                "today_high": None,
                "today_low": None,
                "last_bucket": None,
                "last_close": None,
                "atr_value": None,
            }
            self._states[symbol] = state
        return state

    def _bucket(self, bar: Bar) -> int:
        minutes = bar.ts.hour * 60 + bar.ts.minute
        return max(0, (minutes - DAY_START_MINUTES) // self.period_minutes)

    # ------------------------------------------------------------------
    def on_bar(self, bar: Bar, position: Optional[Position] = None) -> Optional[Signal]:
        state = self._state(bar.symbol)
        state["atr_value"] = state["atr"].update(bar.high, bar.low, bar.close)

        day = bar.ts.date()
        new_day = state["day"] != day
        if new_day:
            if state["day"] is not None and state["day_bars"]:
                profile = build_volume_profile(
                    state["day_bars"],
                    value_area_pct=self.value_area_pct,
                    bins=40,
                )
                if profile is not None:
                    state["prev_profile"] = profile
            state["day"] = day
            state["day_bars"] = []
            state["setup"] = None
            state["today_high"] = float(bar.high)
            state["today_low"] = float(bar.low)
            state["last_bucket"] = self._bucket(bar)
            state["last_close"] = float(bar.close)

        state["day_bars"].append(bar)
        state["today_high"] = max(state["today_high"], float(bar.high))
        state["today_low"] = min(state["today_low"], float(bar.low))

        # 有部位時不產生新訊號
        if position is not None and position.qty != 0:
            state["setup"] = None
            state["last_close"] = float(bar.close)
            return None

        profile: Any = state.get("prev_profile")
        if self.view is not None:
            shared_profile = self.view.prior_day_va(bar.symbol)
            if shared_profile is not None:
                profile = shared_profile
        if profile is None:
            state["last_close"] = float(bar.close)
            return None

        # 新的一天：用開盤相對前日 VA 決定 setup 方向
        if new_day:
            if bar.open > profile.vah:
                state["setup"] = {
                    "side": "sell",
                    "reentered": False,
                    "confirmations": 0,
                    "reentry_bucket": None,
                }
            elif bar.open < profile.val:
                state["setup"] = {
                    "side": "buy",
                    "reentered": False,
                    "confirmations": 0,
                    "reentry_bucket": None,
                }
            state["last_close"] = float(bar.close)
            state["last_bucket"] = self._bucket(bar)
            return None

        setup = state.get("setup")
        if setup is None:
            state["last_close"] = float(bar.close)
            state["last_bucket"] = self._bucket(bar)
            return None

        if bar.ts.time() > self.entry_cutoff:
            state["setup"] = None
            state["last_close"] = float(bar.close)
            state["last_bucket"] = self._bucket(bar)
            return None

        side = setup["side"]
        inside = profile.val <= bar.close <= profile.vah
        bucket = self._bucket(bar)

        # 1) 等待重新進入 VA
        if not setup["reentered"]:
            reentered = (
                (side == "sell" and bar.low <= profile.vah)
                or (side == "buy" and bar.high >= profile.val)
            )
            if reentered:
                setup["reentered"] = True
                setup["reentry_bucket"] = bucket
            state["last_close"] = float(bar.close)
            state["last_bucket"] = bucket
            return None

        # 2) 已重新進入：若又離開 VA 或已穿越到對側，取消
        if side == "sell" and bar.close > profile.vah:
            state["setup"] = None
        elif side == "buy" and bar.close < profile.val:
            state["setup"] = None
        elif side == "sell" and bar.close <= profile.val:
            # 已抵達對側，來不及進場
            state["setup"] = None
        elif side == "buy" and bar.close >= profile.vah:
            state["setup"] = None

        setup = state.get("setup")
        if setup is None:
            state["last_close"] = float(bar.close)
            state["last_bucket"] = bucket
            return None

        # 3) 確認期間：在新的 30 分桶開始時，檢查上一個桶是否收在 VA 內
        prev_close = state.get("last_close")
        inside_prev = (
            prev_close is not None and profile.val <= prev_close <= profile.vah
        )
        if state["last_bucket"] is not None and bucket != state["last_bucket"]:
            finished_bucket = state["last_bucket"]
            if (
                setup["reentry_bucket"] is not None
                and finished_bucket > setup["reentry_bucket"]
                and inside_prev
            ):
                setup["confirmations"] += 1
            elif finished_bucket > setup["reentry_bucket"]:
                # 上一個 30 分桶沒有收在 VA 內 → 重新等待
                setup["confirmations"] = 0

            if setup["confirmations"] >= self.confirmation_periods:
                signal = self._build_signal(bar, profile, setup["side"])
                state["setup"] = None
                state["last_close"] = float(bar.close)
                state["last_bucket"] = bucket
                return signal

        state["last_close"] = float(bar.close)
        state["last_bucket"] = bucket
        return None

    # ------------------------------------------------------------------
    def _build_signal(
        self, bar: Bar, profile: VolumeProfile, side: str
    ) -> Optional[Signal]:
        atr = self._state(bar.symbol).get("atr_value")
        buffer = (atr or 0.0) * self.stop_buffer_atr
        if side == "sell":
            stop_distance = (self._state(bar.symbol)["today_high"] + buffer) - bar.close
            target = profile.val if self.target_mode == "opposite" else profile.poc
            target_distance = bar.close - target
        else:
            stop_distance = bar.close - (self._state(bar.symbol)["today_low"] - buffer)
            target = profile.vah if self.target_mode == "opposite" else profile.poc
            target_distance = target - bar.close

        min_target = (atr or 0.0) * self.min_target_atr
        if stop_distance <= 0 or target_distance <= 0 or target_distance < min_target:
            return None

        return Signal(
            symbol=bar.symbol,
            action=side,
            reason=f"MP80 {side} 開盤在 VA 外 → 回 VA + {self.confirmation_periods} 個 30 分確認",
            stop_distance=stop_distance,
            take_profit_distance=target_distance,
        )
