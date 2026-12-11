"""下單速率／次數上限（防「瘋狗流」狂送單）。

實盤第一道硬防線：不是策略、不是風控，而是「同一段時間最多能送出多少單」。
無論程式邏輯怎麼錯，都不該讓它在 10 秒內送出 50 筆單。

用法（在下單函式最外層呼叫）：

    from tw_futures.execution.order_limit import OrderRateLimiter
    limit = OrderRateLimiter(per_minute=4, per_day=20)
    ok, reason = limit.allow()
    if not ok:
        # 觸發急停，拒絕下單
        raise OrderRejected(reason)

設計：
- 執行緒安全（threading.Lock）。
- 每分鐘上限：滑動 60 秒窗（用 monotonic 時鐘，不受系統改時影響）。
- 每日上限：以 Asia/Taipei 日期為準，跨日自動歸零。
- 只「限制」，不「決定」：回傳 (bool, reason)，由呼叫端決定如何處置（通常=急停）。
"""

from __future__ import annotations

import threading
import time
from collections import deque
from datetime import datetime
from typing import Tuple

from ..constants import TAIPEI


class OrderRateLimiter:
    def __init__(self, per_minute: int = 4, per_day: int = 20) -> None:
        if per_minute < 1 or per_day < 1:
            raise ValueError("per_minute / per_day 必須 ≥ 1")
        self.per_minute = per_minute
        self.per_day = per_day
        self._lock = threading.Lock()
        self._minute_times: deque[float] = deque()  # monotonic 時間戳
        self._day_count = 0
        self._day = None  # 目前計數器的日期
        # 可被測試替換的時鐘
        self._now = lambda: datetime.now(tz=TAIPEI)
        self._mono = time.monotonic

    def allow(self, ts: datetime | None = None) -> Tuple[bool, str]:
        """回傳 (是否放行, 原因)。放行會累計一次。"""
        with self._lock:
            now = ts or self._now()
            self._roll_day(now.date())
            self._prune_minute()

            if len(self._minute_times) >= self.per_minute:
                return False, f"per_minute exceeded ({self.per_minute}/60s)"
            if self._day_count >= self.per_day:
                return False, f"per_day exceeded ({self.per_day}/day)"

            self._minute_times.append(self._mono())
            self._day_count += 1
            return True, "ok"

    def _roll_day(self, today) -> None:
        if self._day != today:
            self._day = today
            self._day_count = 0

    def _prune_minute(self) -> None:
        now = self._mono()
        while self._minute_times and now - self._minute_times[0] > 60.0:
            self._minute_times.popleft()

    def reset(self) -> None:
        """手動歸零（例如人工解除急停後）。"""
        with self._lock:
            self._minute_times.clear()
            self._day_count = 0

    @property
    def stats(self) -> dict:
        with self._lock:
            self._prune_minute()
            return {
                "per_minute": self.per_minute,
                "per_day": self.per_day,
                "minute_used": len(self._minute_times),
                "day_used": self._day_count,
                "day": str(self._day) if self._day else None,
            }
