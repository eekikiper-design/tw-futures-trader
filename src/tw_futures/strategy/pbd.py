"""PBD-inspired 策略（Phase 1）。

來源與限制：
- 參考 Patrick Nill 公開的 PBD 方法：週線 Volume Profile 價值區 + 15 分 K
  的「推動 → 盤整」方框，結合成交量分佈形狀 P / b / D。
- 公開資料沒有完整參數（box 判定、P/b/D 門檻、Footprint 細節），
  因此本檔是「PBD-inspired」，不是 Nill 的完整複製品。

Phase 1 只做：
1. 15 分 K 方框偵測：impulse（N 根內 ATR 倍數的推動）+ consolidation box。
2. P / b / D 分類：用 box 內成交量分佈的 POC 相對位置。
3. 進場：P 向上突破 / b 向下突破；可選「突破後回測」。
4. 停損：方框外側 + ATR buffer；停利：risk_reward × 停損距離。
5. 不做分批出場（引擎目前單一出場），不做 Footprint。

參數（預設值可在 config 或 WF 覆寫）：
    box_bars=8          盤整方框 K 棒數
    impulse_bars=3      推動段 K 棒數
    impulse_atr=1.0     推動段最小幅度（ATR 倍數）
    box_max_atr=2.0     盤整方框最大高度（ATR 倍數）
    atr_period=14
    entry_mode="breakout"   breakout / breakout_retest
    retest_bars=3       突破後最多等幾根 K 棒回測
    stop_buffer_atr=0.25
    risk_reward=1.5
    allow_short=True
    weekly_filter_mode="breakout"   off / value / breakout / poc
    value_area_pct=0.70
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Deque, Dict, List, Optional

from ..models import Bar, Position, Signal
from .base import Strategy
from .indicators import ATR
from .volume_profile import VolumeProfile, build_volume_profile


@dataclass(frozen=True)
class PBDBox:
    high: float
    low: float
    kind: str          # "P" / "b" / "D"
    direction: str     # "up" / "down"
    start_ts: datetime
    end_ts: datetime
    atr: float
    profile: VolumeProfile

    @property
    def height(self) -> float:
        return self.high - self.low


class PBDBoxDetector:
    def __init__(
        self,
        box_bars: int = 8,
        impulse_bars: int = 3,
        impulse_atr: float = 1.5,
        box_max_atr: float = 1.2,
        value_area_pct: float = 0.70,
        atr_period: int = 14,
    ):
        if box_bars < 3 or impulse_bars < 2:
            raise ValueError("box_bars >= 3、impulse_bars >= 2")
        self.box_bars = int(box_bars)
        self.impulse_bars = int(impulse_bars)
        self.impulse_atr = float(impulse_atr)
        self.box_max_atr = float(box_max_atr)
        self.value_area_pct = float(value_area_pct)
        self.atr_period = int(atr_period)

    @property
    def min_bars(self) -> int:
        return self.impulse_bars + self.box_bars + 1

    def update(self, bars: List[Bar], atr: float) -> Optional[PBDBox]:
        if atr is None or atr <= 0 or len(bars) < self.min_bars:
            return None

        impulse = bars[-(self.impulse_bars + self.box_bars):-self.box_bars]
        box_bars = bars[-self.box_bars:]
        if len(impulse) != self.impulse_bars:
            return None

        move = float(impulse[-1].close) - float(impulse[0].close)
        if abs(move) < self.impulse_atr * atr:
            return None
        direction = "up" if move > 0 else "down"

        box_high = max(float(bar.high) for bar in box_bars)
        box_low = min(float(bar.low) for bar in box_bars)
        if box_high <= box_low or (box_high - box_low) > self.box_max_atr * atr:
            return None

        profile = build_volume_profile(
            box_bars,
            value_area_pct=self.value_area_pct,
            bins=20,
        )
        if profile is None:
            return None

        relative_poc = (profile.poc - box_low) / (box_high - box_low)
        if direction == "up" and relative_poc >= 0.55:
            kind = "P"
        elif direction == "down" and relative_poc <= 0.45:
            kind = "b"
        else:
            kind = "D"

        return PBDBox(
            high=box_high,
            low=box_low,
            kind=kind,
            direction=direction,
            start_ts=box_bars[0].ts,
            end_ts=box_bars[-1].ts,
            atr=atr,
            profile=profile,
        )


class PBDStrategy(Strategy):
    name = "pbd_inspired"

    @classmethod
    def default_params(cls) -> Dict[str, Any]:
        return {
            "box_bars": 8,
            "impulse_bars": 3,
            "impulse_atr": 1.0,
            "box_max_atr": 2.0,
            "atr_period": 14,
            "entry_mode": "breakout",
            "retest_bars": 3,
            "stop_buffer_atr": 0.25,
            "risk_reward": 1.5,
            "allow_short": True,
            "weekly_filter_mode": "breakout",
            "value_area_pct": 0.70,
            "max_box_bars": 24,
            "min_bars": 40,
        }

    @classmethod
    def default_grid(cls) -> Dict[str, Any]:
        return {
            "box_bars": [6, 8, 12],
            "impulse_atr": [1.0, 1.5],
        }

    def __init__(self, params: Optional[Dict[str, Any]] = None):
        merged = self.default_params()
        merged.update(params or {})
        super().__init__(merged)

        self.box_bars = int(self.params["box_bars"])
        self.impulse_bars = int(self.params["impulse_bars"])
        self.impulse_atr = float(self.params["impulse_atr"])
        self.box_max_atr = float(self.params["box_max_atr"])
        self.atr_period = int(self.params["atr_period"])
        self.entry_mode = str(self.params.get("entry_mode", "breakout_retest"))
        self.retest_bars = int(self.params["retest_bars"])
        self.stop_buffer_atr = float(self.params["stop_buffer_atr"])
        self.risk_reward = float(self.params["risk_reward"])
        self.allow_short = bool(self.params["allow_short"])
        self.weekly_filter_mode = str(self.params.get("weekly_filter_mode", "off"))
        self.value_area_pct = float(self.params["value_area_pct"])
        self.max_box_bars = int(self.params["max_box_bars"])
        self.min_bars = int(self.params["min_bars"])

        if self.entry_mode not in ("breakout", "breakout_retest"):
            raise ValueError("entry_mode 必須是 breakout 或 breakout_retest")
        if self.weekly_filter_mode not in ("off", "value", "breakout", "poc"):
            raise ValueError("weekly_filter_mode 必須是 off/value/breakout/poc")
        if self.risk_reward <= 0:
            raise ValueError("risk_reward 必須 > 0")

        self._detector = PBDBoxDetector(
            box_bars=self.box_bars,
            impulse_bars=self.impulse_bars,
            impulse_atr=self.impulse_atr,
            box_max_atr=self.box_max_atr,
            value_area_pct=self.value_area_pct,
            atr_period=self.atr_period,
        )
        self._states: Dict[str, Dict[str, Any]] = {}

    def reset(self) -> None:
        self._states.clear()

    def feature_config(self) -> Dict[str, Any]:
        return {
            "atr": {"period": self.atr_period},
            "weekly_vp": {
                "value_area_pct": self.value_area_pct,
                "bins": 40,
                "min_week_bars": 20,
            },
        }

    # ------------------------------------------------------------------
    def _state(self, symbol: str) -> Dict[str, Any]:
        state = self._states.get(symbol)
        if state is None:
            state = {
                "bars": deque(maxlen=max(600, self.min_bars * 4)),
                "atr": ATR(self.atr_period),
                "count": 0,
                "week": None,
                "week_bars": [],
                "weekly_profile": None,
                "box": None,
                "box_age": 0,
                "breakout": None,
                "last_box_end": None,
            }
            self._states[symbol] = state
        return state

    # ------------------------------------------------------------------
    def _update_weekly(self, state: Dict[str, Any], bar: Bar) -> None:
        iso = bar.ts.isocalendar()
        week = (iso[0], iso[1])
        if state["week"] != week:
            if state["week"] is not None and state["week_bars"]:
                profile = build_volume_profile(
                    state["week_bars"],
                    value_area_pct=self.value_area_pct,
                    bins=40,
                )
                if profile is not None:
                    state["weekly_profile"] = profile
            state["week"] = week
            state["week_bars"] = []
        state["week_bars"].append(bar)
        if len(state["week_bars"]) > 1000:
            state["week_bars"] = state["week_bars"][-1000:]

    def _weekly_allows(
        self,
        state: Dict[str, Any],
        side: str,
        box: PBDBox,
        price: float,
        symbol: Optional[str] = None,
    ) -> bool:
        """用前一週 Volume Profile 價值區過濾逆勢交易。

        off      : 不過濾
        value    : 多單方框不可完全在 VAL 之下；空單方框不可完全在 VAH 之上
        breakout : 多單方框必須在 VAH 之上；空單方框必須在 VAL 之下
        poc      : 多單價格需在週 POC 之上；空單價格需在週 POC 之下
        """
        if self.weekly_filter_mode == "off":
            return True
        profile = None
        if self.view is not None and symbol is not None:
            profile = self.view.weekly_vp(symbol)
        if profile is None:
            profile = state.get("weekly_profile")
        if profile is None:
            return False
        if self.weekly_filter_mode == "value":
            return box.low >= profile.val if side == "buy" else box.high <= profile.vah
        if self.weekly_filter_mode == "breakout":
            return box.low > profile.vah if side == "buy" else box.high < profile.val
        # poc
        return price >= profile.poc if side == "buy" else price <= profile.poc

    def _build_signal(
        self,
        symbol: str,
        side: str,
        box: PBDBox,
        price: float,
        reason: str,
    ) -> Optional[Signal]:
        buffer = self.stop_buffer_atr * box.atr
        if side == "buy":
            stop_distance = price - (box.low - buffer)
        else:
            stop_distance = (box.high + buffer) - price
        if stop_distance <= 0:
            return None
        return Signal(
            symbol=symbol,
            action=side,
            reason=reason,
            stop_distance=stop_distance,
            take_profit_distance=stop_distance * self.risk_reward,
        )

    # ------------------------------------------------------------------
    def on_bar(self, bar: Bar, position: Optional[Position] = None) -> Optional[Signal]:
        state = self._state(bar.symbol)
        state["count"] += 1
        state["bars"].append(bar)
        atr = state["atr"].update(bar.high, bar.low, bar.close)
        self._update_weekly(state, bar)

        if state["count"] < self.min_bars or atr is None or atr <= 0:
            return None

        # 有部位時不產生新訊號；引擎負責停損/停利/收盤平倉
        if position is not None and position.qty != 0:
            state["box"] = None
            state["breakout"] = None
            return None

        # 先看目前方框的突破狀態
        box: Optional[PBDBox] = state.get("box")
        if box is None:
            candidate = self._detector.update(list(state["bars"]), atr)
            if candidate is None:
                return None
            if candidate.end_ts == state.get("last_box_end"):
                return None
            state["last_box_end"] = candidate.end_ts
            if candidate.kind == "D":
                return None
            state["box"] = candidate
            state["box_age"] = 0
            state["breakout"] = None
            return None

        # 方框過期：太久沒突破就失效，避免一個舊方框卡住後續訊號
        state["box_age"] += 1
        if state["box_age"] > self.max_box_bars:
            state["box"] = None
            state["breakout"] = None
            return None

        # 方框失效：價格收在相反方向
        if box.kind == "P" and bar.close < box.low:
            state["box"] = None
            state["breakout"] = None
            return None
        if box.kind == "b" and bar.close > box.high:
            state["box"] = None
            state["breakout"] = None
            return None

        side = "buy" if box.kind == "P" else "sell"
        if not self.allow_short and side == "sell":
            state["box"] = None
            return None

        breakout = state.get("breakout")

        if breakout is None:
            # 真突破：收盤價穿出方框
            if side == "buy" and bar.close > box.high:
                breakout = {"side": side, "count": 0, "box": box}
                state["breakout"] = breakout
            elif side == "sell" and bar.close < box.low:
                breakout = {"side": side, "count": 0, "box": box}
                state["breakout"] = breakout
            else:
                return None

            if self.entry_mode == "breakout":
                if not self._weekly_allows(state, side, box, bar.close, bar.symbol):
                    state["box"] = None
                    state["breakout"] = None
                    return None
                signal = self._build_signal(
                    bar.symbol, side, box, bar.close,
                    reason=f"PBD {box.kind} 突破（{self.entry_mode}）",
                )
                state["box"] = None
                state["breakout"] = None
                return signal
            return None

        # 突破後等待回測
        breakout["count"] += 1
        if breakout["count"] > self.retest_bars:
            state["box"] = None
            state["breakout"] = None
            return None

        if side == "buy":
            retest = bar.low <= box.high and bar.close >= box.high
            failed = bar.close < box.low
        else:
            retest = bar.high >= box.low and bar.close <= box.low
            failed = bar.close > box.high

        if failed:
            state["box"] = None
            state["breakout"] = None
            return None
        if not retest:
            return None
        if not self._weekly_allows(state, side, box, bar.close, bar.symbol):
            state["box"] = None
            state["breakout"] = None
            return None

        signal = self._build_signal(
            bar.symbol, side, box, bar.close,
            reason=f"PBD {box.kind} 突破回測（{self.entry_mode}）",
        )
        state["box"] = None
        state["breakout"] = None
        return signal
