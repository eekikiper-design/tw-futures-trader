"""即時串流資料品質監控（P1）。

參考 TradingView 的資料流原則：
- 歷史/即時分離
- 重連後 reset cache / 補歷史
- 延遲與 stale 要可觀測
- 串流只負責即時資料，不把 snapshot 混進來

本模組只做「監控與封鎖新進場」，不偷偷補值。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time
from typing import Any, Dict, List, Optional

from .constants import TAIPEI


def _as_taipei(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=TAIPEI)
    return value.astimezone(TAIPEI)


@dataclass
class SymbolQuality:
    symbol: str
    status: str = "waiting"
    critical: bool = False
    last_tick_ts: Optional[str] = None
    last_bar_ts: Optional[str] = None
    tick_age_sec: Optional[float] = None
    bar_age_sec: Optional[float] = None
    ticks: int = 0
    bars: int = 0
    gaps: int = 0
    duplicates: int = 0
    out_of_order: int = 0
    invalid: int = 0
    errors: int = 0
    reasons: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "symbol": self.symbol,
            "status": self.status,
            "critical": self.critical,
            "last_tick_ts": self.last_tick_ts,
            "last_bar_ts": self.last_bar_ts,
            "tick_age_sec": self.tick_age_sec,
            "bar_age_sec": self.bar_age_sec,
            "ticks": self.ticks,
            "bars": self.bars,
            "gaps": self.gaps,
            "duplicates": self.duplicates,
            "out_of_order": self.out_of_order,
            "invalid": self.invalid,
            "errors": self.errors,
            "reasons": list(self.reasons),
        }


class StreamQualityMonitor:
    def __init__(
        self,
        bar_interval_min: int = 5,
        session_start: time = time(8, 45),
        session_end: time = time(13, 45),
        tick_stale_sec: float = 15.0,
        bar_stale_intervals: float = 2.5,
        halt_after_sec: float = 30.0,
        max_gaps: int = 3,
        max_duplicates: int = 1,
    ):
        self.bar_interval_min = max(1, int(bar_interval_min))
        self.session_start = session_start
        self.session_end = session_end
        self.tick_stale_sec = float(tick_stale_sec)
        self.bar_stale_intervals = float(bar_stale_intervals)
        self.halt_after_sec = float(halt_after_sec)
        self.max_gaps = int(max_gaps)
        self.max_duplicates = int(max_duplicates)
        self._states: Dict[str, SymbolQuality] = {}

    # ------------------------------------------------------------------
    def _state(self, symbol: str) -> SymbolQuality:
        state = self._states.get(symbol)
        if state is None:
            state = SymbolQuality(symbol=symbol)
            self._states[symbol] = state
        return state

    def _in_session(self, now: datetime) -> bool:
        if now.weekday() >= 5:
            return False
        return self.session_start <= now.time() <= self.session_end

    def on_tick(self, tick: Any, now: Optional[datetime] = None) -> SymbolQuality:
        now = _as_taipei(now or datetime.now(tz=TAIPEI))
        state = self._state(str(tick.symbol))
        ts = _as_taipei(tick.ts)
        price = float(getattr(tick, "price", 0) or 0.0)
        if price <= 0:
            state.invalid += 1
        if state.last_tick_ts is not None:
            previous = datetime.fromisoformat(state.last_tick_ts)
            if ts < previous:
                state.out_of_order += 1
            elif ts == previous:
                state.duplicates += 1
        state.ticks += 1
        state.last_tick_ts = ts.isoformat()
        self.evaluate(now)
        return state

    def on_bar(self, bar: Any, now: Optional[datetime] = None) -> SymbolQuality:
        now = _as_taipei(now or datetime.now(tz=TAIPEI))
        state = self._state(str(bar.symbol))
        ts = _as_taipei(bar.ts)
        high, low = float(bar.high), float(bar.low)
        open_, close = float(bar.open), float(bar.close)
        if high < low or high < open_ or high < close or low > open_ or low > close or close <= 0:
            state.invalid += 1

        if state.last_bar_ts is not None:
            previous = datetime.fromisoformat(state.last_bar_ts)
            if ts == previous:
                state.duplicates += 1
            elif ts < previous:
                state.out_of_order += 1
            elif ts.date() == previous.date():
                delta_min = (ts - previous).total_seconds() / 60.0
                if delta_min > self.bar_interval_min * 1.5:
                    state.gaps += max(1, int(delta_min // self.bar_interval_min) - 1)

        state.bars += 1
        state.last_bar_ts = ts.isoformat()
        self.evaluate(now)
        return state

    def on_error(self, message: str, now: Optional[datetime] = None) -> None:
        if not self._states:
            return
        # 錯誤記到最近有資料的標的；若沒有，建立 "*" 狀態
        state = next(iter(self._states.values()))
        state.errors += 1
        state.reasons.append(str(message))
        self.evaluate(now)

    # ------------------------------------------------------------------
    def evaluate(self, now: Optional[datetime] = None) -> None:
        now = _as_taipei(now or datetime.now(tz=TAIPEI))
        in_session = self._in_session(now)
        for state in self._states.values():
            reasons: List[str] = []
            critical = False
            status = "ok"

            if not in_session:
                status = "closed"
                reasons.append("非交易時段")
            elif state.last_tick_ts is None:
                status = "missing"
                reasons.append("尚未收到 tick")
            else:
                tick_ts = datetime.fromisoformat(state.last_tick_ts)
                state.tick_age_sec = max(0.0, (now - tick_ts).total_seconds())
                if state.tick_age_sec > self.tick_stale_sec:
                    status = "stale"
                    reasons.append(f"tick 已 {state.tick_age_sec:.0f} 秒未更新")
                    if state.tick_age_sec > self.halt_after_sec:
                        critical = True

                if state.last_bar_ts is not None:
                    bar_ts = datetime.fromisoformat(state.last_bar_ts)
                    state.bar_age_sec = max(0.0, (now - bar_ts).total_seconds())
                    max_bar_age = self.bar_interval_min * 60 * self.bar_stale_intervals
                    if state.bar_age_sec > max_bar_age:
                        status = "stale"
                        reasons.append(f"bar 已 {state.bar_age_sec:.0f} 秒未更新")
                        if state.bar_age_sec > max_bar_age + self.halt_after_sec:
                            critical = True

            if state.gaps > self.max_gaps:
                status = "degraded" if status == "ok" else status
                reasons.append(f"缺 bar {state.gaps}")
            if state.duplicates > self.max_duplicates:
                status = "degraded" if status == "ok" else status
                reasons.append(f"重複 {state.duplicates}")
            if state.out_of_order > 0:
                status = "degraded" if status == "ok" else status
                reasons.append(f"亂序 {state.out_of_order}")
            if state.invalid > 0:
                status = "degraded" if status in ("ok", "closed") else status
                reasons.append(f"無效資料 {state.invalid}")
            if state.errors > 0:
                status = "degraded" if status == "ok" else status
                reasons.append(f"錯誤 {state.errors}")

            state.status = status
            state.critical = critical
            state.reasons = reasons

    @property
    def critical(self) -> bool:
        return any(state.critical for state in self._states.values())

    def snapshot(self, now: Optional[datetime] = None) -> Dict[str, Any]:
        self.evaluate(now)
        states = [state.to_dict() for state in self._states.values()]
        statuses = {state["status"] for state in states}
        if not states:
            overall = "waiting"
        elif any(state["critical"] for state in states):
            overall = "critical"
        elif "stale" in statuses:
            overall = "stale"
        elif "degraded" in statuses:
            overall = "degraded"
        elif "missing" in statuses:
            overall = "missing"
        elif statuses == {"closed"}:
            overall = "closed"
        else:
            overall = "ok"
        return {
            "status": overall,
            "critical": any(state["critical"] for state in states),
            "bar_interval_min": self.bar_interval_min,
            "symbols": states,
            "updated_at": _as_taipei(datetime.now(tz=TAIPEI)).isoformat(),
        }
