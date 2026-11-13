"""Shioaji 歷史 K 線資料源。

注意（Shioaji 官方文件）：
- `api.kbars()` 單次查詢區間不可超過 30 個日曆天，本模組自動切段。
- `kbars.ts` 是奈秒時間戳，直接 `pd.to_datetime` 解出的就是台灣市場牆鐘時間，
  不要再 +8 小時；若需要時區，直接 `tz_localize("Asia/Taipei")`，不要先當 UTC。
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Iterator, List, Optional, Tuple

import pandas as pd

from ..config import Config
from ..constants import TAIPEI
from ..contracts import ContractSpec
from .base import DataError, DataFeed, filter_session, normalize_bars


def date_chunks(start: date, end: date, chunk_days: int = 29) -> Iterator[Tuple[date, date]]:
    """把日期區間切成 <= chunk_days 的段落（Shioaji 上限 30 天）。"""
    if end < start:
        raise ValueError("end 不可早於 start")
    chunk_days = max(1, min(int(chunk_days), 29))
    cursor = start
    while cursor <= end:
        chunk_end = min(cursor + timedelta(days=chunk_days - 1), end)
        yield cursor, chunk_end
        cursor = chunk_end + timedelta(days=1)


def kbars_to_frame(kbars) -> pd.DataFrame:
    """把 Shioaji KBars 物件轉成標準 DataFrame。"""
    if kbars is None:
        return pd.DataFrame()
    ts = pd.to_datetime(list(kbars.ts))
    frame = pd.DataFrame(
        {
            "open": list(kbars.Open),
            "high": list(kbars.High),
            "low": list(kbars.Low),
            "close": list(kbars.Close),
            "volume": list(kbars.Volume),
        },
        index=pd.DatetimeIndex(ts, name="ts"),
    )
    if frame.index.tz is None:
        frame.index = frame.index.tz_localize(TAIPEI)
    return normalize_bars(frame)


class ShioajiDataFeed(DataFeed):
    """需要已連線的 `ShioajiSession`。"""

    def __init__(self, session, config: Config):
        self.session = session
        self.config = config
        self.chunk_days = config.data.shioaji.chunk_days
        self.cache_dir = config.data.shioaji.cache_dir

    def describe(self) -> str:
        return "ShioajiDataFeed(kbars)"

    def load(self, spec: ContractSpec, start: date, end: date) -> pd.DataFrame:
        contract = self.session.contract_for(spec)
        frames: List[pd.DataFrame] = []

        for chunk_start, chunk_end in date_chunks(start, end, self.chunk_days):
            kbars = self.session.api.kbars(
                contract=contract,
                start=chunk_start.isoformat(),
                end=chunk_end.isoformat(),
            )
            frame = kbars_to_frame(kbars)
            if not frame.empty:
                frames.append(frame)

        if not frames:
            return pd.DataFrame()

        merged = pd.concat(frames)
        merged = merged[~merged.index.duplicated(keep="last")].sort_index()
        merged = filter_session(merged)
        merged = merged[(merged.index.date >= start) & (merged.index.date <= end)]

        if self.cache_dir is not None and not merged.empty:
            try:
                self._save_cache(spec, merged)
            except OSError:
                pass  # 快取失敗不影響交易邏輯
        return merged

    def _save_cache(self, spec: ContractSpec, frame: pd.DataFrame) -> None:
        assert self.cache_dir is not None
        directory = Path(self.cache_dir) / spec.underlying
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{spec.underlying}_{spec.product or 'auto'}_kbars.csv"
        out = frame.reset_index()
        out.to_csv(path, index=False, encoding="utf-8")
