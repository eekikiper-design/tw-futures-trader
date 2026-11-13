"""離線重播：把歷史 1 分 K 轉成即時 tick，餵給 LiveEngine。

用途：在**還沒有永豐帳號 / API Key** 的情況下，完整驗證 paper/live 引擎：
K 棒聚合、策略訊號、風控、模擬撮合、SQLite 日誌、Telegram、Kill Switch、收盤平倉。

注意：重播資料的買賣價是用「收盤價 ± 半個 tick」模擬，
      不是真實委買委賣，因此只用來驗證流程，不用來評估策略好壞。
"""

from __future__ import annotations

import queue
import threading
import time
from datetime import timedelta
from typing import Dict, Iterable, List, Optional

import pandas as pd

from ..contracts import ContractSpec
from ..models import Tick


def bars_to_ticks(frame: pd.DataFrame, spec: ContractSpec, ticks_per_bar: int = 4) -> List[Tick]:
    """把 1 分 K 拆成多筆 tick（open → high → low → close），保留 OHLC 形狀。"""
    if frame is None or frame.empty:
        return []

    ticks: List[Tick] = []
    for ts, row in frame.iterrows():
        o, h, l, c = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"])
        vol = float(row.get("volume", 0.0)) / max(ticks_per_bar, 1)
        tick_size = spec.tick_for(c)
        prices = [o, h, l, c]
        if ticks_per_bar > 4:  # 需要更多 tick 時重複 close
            prices += [c] * (ticks_per_bar - 4)
        offsets = [30, 20, 10, 0] + [0] * max(0, ticks_per_bar - 4)

        for i, (price, offset) in enumerate(zip(prices[:ticks_per_bar], offsets)):
            tick_ts = ts - timedelta(seconds=offset)
            ticks.append(
                Tick(
                    symbol=spec.underlying,
                    ts=tick_ts,
                    price=price,
                    volume=vol,
                    bid=max(price - tick_size / 2, tick_size),
                    ask=price + tick_size / 2,
                )
            )
    return ticks


def merge_ticks(ticks_by_symbol: Dict[str, List[Tick]]) -> List[Tick]:
    merged: List[Tick] = []
    for items in ticks_by_symbol.values():
        merged.extend(items)
    merged.sort(key=lambda t: (t.ts, t.symbol))
    return merged


class ReplaySession:
    """模擬 `ShioajiSession` 的最小介面，讓 LiveEngine 可以原封不動跑。"""

    def __init__(self, ticks: Iterable[Tick], speed: float = 0.0):
        self.tick_queue: "queue.Queue" = queue.Queue(maxsize=20000)
        self.latest: Dict[str, Tick] = {}
        self._ticks = list(ticks)
        self.speed = float(speed)
        self._thread: Optional[threading.Thread] = None
        self._stop = False

    # -- ShioajiSession 介面 ---------------------------------------------
    def resolve(self, spec: ContractSpec) -> ContractSpec:
        return spec

    def subscribe(self, spec: ContractSpec) -> None:
        return None

    # -- 重播 -------------------------------------------------------------
    def start(self) -> "ReplaySession":
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def _run(self) -> None:
        delay = 1.0 / self.speed if self.speed > 0 else 0.0
        for tick in self._ticks:
            if self._stop:
                break
            self.latest[tick.symbol] = tick
            self.tick_queue.put(tick)
            if delay:
                time.sleep(delay)
        self.tick_queue.put(None)  # 結束哨兵：LiveEngine 收到後收尾

    def stop(self) -> None:
        self._stop = True

    def join(self, timeout: Optional[float] = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout=timeout)
