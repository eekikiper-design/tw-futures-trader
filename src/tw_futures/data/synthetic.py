"""內建合成行情：讓整個系統在沒有帳號、沒有網路的情況下也能跑與測試。

特性：
- 只產生一般交易時段（08:45–13:45）的 1 分 K，週末不產出。
- 以幾何布朗運動 + 盤中 U 型波動率產生價格，依契約 tick 四捨五入。
- 同一 seed / 同一標的 → 結果可重現。
"""

from __future__ import annotations

import hashlib
from datetime import date, datetime, time, timedelta
from typing import Iterator, List

import numpy as np
import pandas as pd

from ..config import Config
from ..constants import DAY_SESSION_END, DAY_SESSION_START, TAIPEI
from ..contracts import ContractSpec
from .base import BARS_COLUMNS, DataFeed, empty_bars

_MINUTES_PER_DAY = 300  # 08:45–13:45
_FIRST_BAR_TIME = time(8, 46)  # 第一根 1 分 K 標記 08:46（右標記）


def _stable_seed(symbol: str) -> int:
    digest = hashlib.md5(symbol.encode("utf-8")).hexdigest()
    return int(digest[:8], 16)


def trading_days(start: date, end: date) -> List[date]:
    """回傳區間內的週一至週五（不含國定假日；回測請注意）。"""
    if end < start:
        raise ValueError("end 不可早於 start")
    days: List[date] = []
    cursor = start
    while cursor <= end:
        if cursor.weekday() < 5:
            days.append(cursor)
        cursor += timedelta(days=1)
    return days


def _session_times(day: date) -> Iterator[datetime]:
    start_dt = datetime.combine(day, _FIRST_BAR_TIME).replace(tzinfo=TAIPEI)
    for i in range(_MINUTES_PER_DAY):
        yield start_dt + timedelta(minutes=i)


class SyntheticFeed(DataFeed):
    def __init__(self, config: Config):
        self.config = config
        self._cache: dict = {}

    def describe(self) -> str:
        return f"SyntheticFeed(seed={self.config.data.synthetic.seed})"

    def load(self, spec: ContractSpec, start: date, end: date) -> pd.DataFrame:
        key = (spec.underlying, start, end)
        if key in self._cache:
            return self._cache[key].copy()

        cfg = self.config.data.synthetic
        days = trading_days(start, end)
        if not days:
            return empty_bars()

        seed = (int(cfg.seed) * 1_000_003 + _stable_seed(spec.underlying)) % (2**32)
        rng = np.random.default_rng(seed)

        base = float(spec.base_price or cfg.base_price or 100.0)
        daily_vol = float(cfg.daily_vol)
        minute_vol = daily_vol / np.sqrt(_MINUTES_PER_DAY)
        drift = float(cfg.drift)

        # 盤中波動率 U 型：開盤/收盤較高、中午較低
        minutes = np.arange(1, _MINUTES_PER_DAY + 1)
        u_shape = (
            0.75
            + 0.55 * np.exp(-((minutes - 1) / 35.0) ** 2)
            + 0.45 * np.exp(-((_MINUTES_PER_DAY - minutes) / 30.0) ** 2)
        )

        # 均值回歸 + 每日跳空 + 盤中隨機漫步（避免長區間價格無限制漂移）
        kappa = float(getattr(cfg, "mean_reversion", 0.0) or 0.0)
        anchor = np.log(base)
        shocks = rng.normal(0.0, 1.0, size=(len(days), _MINUTES_PER_DAY))
        day_gaps = rng.normal(0.0, daily_vol * 0.25, size=len(days))

        log_level = np.full(len(days), anchor)
        prices = np.empty_like(shocks)
        for i in range(_MINUTES_PER_DAY):
            noise = minute_vol * u_shape[i] * shocks[:, i]
            gap = day_gaps if i == 0 else 0.0
            log_level = log_level + drift + kappa * (anchor - log_level) + noise + gap
            prices[:, i] = np.exp(log_level)
        opens = np.concatenate(
            [np.full((len(days), 1), base), prices[:, :-1]], axis=1
        )
        opens[:, 0] = np.concatenate([[base], prices[:-1, -1]])

        tick = spec.tick_for(float(np.median(prices)))
        wick = rng.exponential(scale=tick * 0.8, size=prices.shape)
        highs = np.maximum(opens, prices) + wick
        lows = np.minimum(opens, prices) - wick
        lows = np.maximum(lows, tick)

        def _round(values: np.ndarray) -> np.ndarray:
            return np.round(values / tick) * tick

        opens_r, highs_r, lows_r, closes_r = map(
            _round, (opens, highs, lows, prices)
        )
        highs_r = np.maximum.reduce([highs_r, opens_r, closes_r])
        lows_r = np.minimum.reduce([lows_r, opens_r, closes_r])

        volumes = rng.lognormal(mean=6.0, sigma=0.6, size=prices.shape).astype("int64")

        index = pd.DatetimeIndex(
            [ts for day in days for ts in _session_times(day)], name="ts"
        )
        frame = pd.DataFrame(
            {
                "open": opens_r.reshape(-1),
                "high": highs_r.reshape(-1),
                "low": lows_r.reshape(-1),
                "close": closes_r.reshape(-1),
                "volume": volumes.reshape(-1),
            },
            index=index,
        )[BARS_COLUMNS]
        self._cache[key] = frame
        return frame.copy()
