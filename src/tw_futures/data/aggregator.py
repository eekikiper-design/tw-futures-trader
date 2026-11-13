"""即時 tick → N 分 K 的聚合器（live / paper 模式使用）。"""

from __future__ import annotations

import math
from datetime import datetime, time, timedelta
from typing import Dict, List, Optional

from ..constants import DAY_SESSION_START, TAIPEI
from ..models import Bar


class BarAggregator:
    """把逐筆成交價聚合成固定週期的 K 棒（右標記，對齊開盤時間）。

    - 週期 5 分、開盤 08:45 → 08:46~08:50 的 tick 聚成一根標記 08:50 的 K 棒。
    - bar 只在「跨到下一根」或呼叫 flush() 時產出，避免偷看未來。
    """

    def __init__(self, interval_min: int, session_start: time = DAY_SESSION_START):
        if interval_min <= 0:
            raise ValueError("interval_min 必須 > 0")
        self.interval_min = int(interval_min)
        self.session_start = session_start
        self._state: Dict[str, dict] = {}

    def _bucket_end(self, ts: datetime) -> datetime:
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=TAIPEI)
        else:
            ts = ts.astimezone(TAIPEI)
        offset = timedelta(
            hours=self.session_start.hour,
            minutes=self.session_start.minute,
            seconds=self.session_start.second,
        )
        day_open = ts.replace(hour=0, minute=0, second=0, microsecond=0) + offset
        minutes = (ts - day_open).total_seconds() / 60.0
        n = max(1, math.ceil(minutes / self.interval_min))
        return day_open + timedelta(minutes=n * self.interval_min)

    def add(
        self, symbol: str, ts: datetime, price: float, volume: float = 0.0
    ) -> List[Bar]:
        """加入一筆 tick；若跨週期則回傳已完成的 K 棒（可能 0 或 1 根）。"""
        if price is None or price <= 0:
            return []
        bucket = self._bucket_end(ts)
        state = self._state.get(symbol)
        completed: List[Bar] = []

        if state is None:
            self._state[symbol] = {
                "bucket": bucket,
                "open": price,
                "high": price,
                "low": price,
                "close": price,
                "volume": float(volume or 0),
            }
            return completed

        if bucket > state["bucket"]:
            completed.append(
                Bar(
                    symbol=symbol,
                    ts=state["bucket"],
                    open=state["open"],
                    high=state["high"],
                    low=state["low"],
                    close=state["close"],
                    volume=state["volume"],
                )
            )
            self._state[symbol] = {
                "bucket": bucket,
                "open": price,
                "high": price,
                "low": price,
                "close": price,
                "volume": float(volume or 0),
            }
        elif bucket == state["bucket"]:
            state["high"] = max(state["high"], price)
            state["low"] = min(state["low"], price)
            state["close"] = price
            state["volume"] += float(volume or 0)
        # bucket < state["bucket"]：過期 tick，忽略
        return completed

    def flush(self, symbol: Optional[str] = None) -> List[Bar]:
        """強制結束目前未完成的 K 棒（收盤/斷線時使用）。"""
        symbols = [symbol] if symbol else list(self._state)
        bars: List[Bar] = []
        for sym in symbols:
            state = self._state.pop(sym, None)
            if state is None:
                continue
            bars.append(
                Bar(
                    symbol=sym,
                    ts=state["bucket"],
                    open=state["open"],
                    high=state["high"],
                    low=state["low"],
                    close=state["close"],
                    volume=state["volume"],
                )
            )
        return bars

    def last_price(self, symbol: str) -> Optional[float]:
        state = self._state.get(symbol)
        return None if state is None else float(state["close"])
