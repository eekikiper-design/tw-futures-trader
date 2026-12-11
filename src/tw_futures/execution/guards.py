"""防護層統一出入口（供「非引擎」腳本與引擎共用）。

目的：把「上實盤前不能少」的防護元件集中成一個 import，避免每支腳本各自剪貼一份。

用法（例如 monitor_spread.py）：

    from tw_futures.execution.guards import KillSwitch, OrderRateLimiter, RunnerLock

    lock = RunnerLock("data/runner.lock", mode="spread")
    kill = KillSwitch("KILL_SWITCH")
    limit = OrderRateLimiter(per_minute=4, per_day=20)

這三件都是「引擎同款」，不是腳本的廉價副本：
- RunnerLock    → 防止同一時間兩個進程下單
- KillSwitch    → 檔案式急停（只准平倉、禁開新倉）
- OrderRateLimiter → 每分鐘/每日下單次數上限（防狂送單）

在腳本裡暫時共用，等價差策略收斂進引擎後，腳本退場、引擎直接用同一批模組。
"""

from __future__ import annotations

from ..runner import RunnerLock, RunnerLockError, read_lock, retry_call
from .kill_switch import KillSwitch
from .order_limit import OrderRateLimiter

__all__ = [
    "KillSwitch",
    "OrderRateLimiter",
    "RunnerLock",
    "RunnerLockError",
    "read_lock",
    "retry_call",
]
