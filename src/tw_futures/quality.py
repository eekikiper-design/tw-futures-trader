"""資料品質檢查（P1）。

檢查項目：
- 缺 bar / 日內斷層（trading-day session 內）
- 重複 timestamp
- 無效 OHLC
- 零成交量
- 資料新鮮度（可選）
- 綜合分數 0–100 與 warnings
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from .constants import TAIPEI

DEFAULT_START_MINUTES = 8 * 60 + 45
DEFAULT_END_MINUTES = 13 * 60 + 45


@dataclass
class QualityReport:
    symbol: str
    source: str
    rows: int
    expected_bars: int
    missing_bars: int
    duplicates: int
    invalid_ohlc: int
    zero_volume: int
    gaps: int
    first_ts: Optional[str]
    last_ts: Optional[str]
    score: float
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _normalize_frame(frame: pd.DataFrame) -> pd.DataFrame:
    if "ts" in frame.columns:
        frame = frame.set_index("ts")
    index = pd.to_datetime(frame.index, utc=True)
    if getattr(index, "tz", None) is not None:
        index = index.tz_convert(TAIPEI)
    frame = frame.copy()
    frame.index = index
    return frame.sort_index()


def check_bars(
    frame: pd.DataFrame,
    symbol: str,
    source: str = "csv",
    interval_min: int = 1,
    session_start: int = DEFAULT_START_MINUTES,
    session_end: int = DEFAULT_END_MINUTES,
    stale_seconds: Optional[int] = None,
) -> QualityReport:
    if frame is None or frame.empty:
        return QualityReport(
            symbol=symbol, source=source, rows=0, expected_bars=0,
            missing_bars=0, duplicates=0, invalid_ohlc=0, zero_volume=0,
            gaps=0, first_ts=None, last_ts=None, score=0.0,
            warnings=["沒有資料"],
        )

    frame = _normalize_frame(frame)
    minutes = frame.index.hour * 60 + frame.index.minute
    day = frame[(minutes >= session_start) & (minutes <= session_end)].copy()
    rows = len(day)
    if rows == 0:
        return QualityReport(
            symbol=symbol, source=source, rows=0,
            expected_bars=0, missing_bars=0, duplicates=0,
            invalid_ohlc=0, zero_volume=0, gaps=0,
            first_ts=None, last_ts=None, score=0.0,
            warnings=["日盤時段內沒有資料"],
        )

    duplicates = int(day.index.duplicated().sum())
    required = ["open", "high", "low", "close"]
    missing_columns = [column for column in required if column not in day.columns]
    if missing_columns:
        return QualityReport(
            symbol=symbol, source=source, rows=rows,
            expected_bars=0, missing_bars=0, duplicates=duplicates,
            invalid_ohlc=0, zero_volume=0, gaps=0,
            first_ts=day.index[0].isoformat(), last_ts=day.index[-1].isoformat(),
            score=0.0, warnings=[f"缺少欄位：{','.join(missing_columns)}"],
        )

    high, low = day["high"].astype(float), day["low"].astype(float)
    open_, close = day["open"].astype(float), day["close"].astype(float)
    invalid = (
        (high < low)
        | (high < open_)
        | (high < close)
        | (low > open_)
        | (low > close)
        | (close <= 0)
    )
    invalid_ohlc = int(invalid.sum())

    volume = day["volume"].astype(float) if "volume" in day.columns else None
    zero_volume = int((volume <= 0).sum()) if volume is not None else 0

    counts = day.groupby(day.index.date).size()
    expected_per_day = max(1, int((session_end - session_start) / max(interval_min, 1)))
    expected_bars = int(expected_per_day * len(counts))
    missing_bars = int(sum(max(0, expected_per_day - int(count)) for count in counts))

    gaps = 0
    gap_threshold = max(interval_min * 5, 5)
    for _, group in day.groupby(day.index.date):
        deltas = group.index.to_series().diff().dt.total_seconds().dropna() / 60.0
        gaps += int((deltas > gap_threshold).sum())

    warnings: List[str] = []
    missing_ratio = missing_bars / expected_bars if expected_bars else 0.0
    if missing_ratio > 0.05:
        warnings.append(f"缺 bar {missing_bars}/{expected_bars}（{missing_ratio:.1%}）")
    if duplicates:
        warnings.append(f"重複 timestamp {duplicates}")
    if invalid_ohlc:
        warnings.append(f"無效 OHLC {invalid_ohlc}")
    if zero_volume:
        warnings.append(f"零成交量 {zero_volume}")
    if gaps:
        warnings.append(f"日內斷層 {gaps}")
    if stale_seconds is not None:
        try:
            age = (datetime.now(tz=TAIPEI) - day.index[-1]).total_seconds()
            if age > stale_seconds:
                warnings.append(f"資料過舊（{age / 60:.0f} 分鐘）")
        except Exception:
            pass

    score = 100.0
    score -= min(40.0, missing_ratio * 40.0)
    score -= (duplicates / max(rows, 1)) * 30.0
    score -= (invalid_ohlc / max(rows, 1)) * 100.0
    score -= (zero_volume / max(rows, 1)) * 15.0
    score -= min(20.0, gaps * 0.2)
    score = max(0.0, min(100.0, score))

    return QualityReport(
        symbol=symbol,
        source=source,
        rows=rows,
        expected_bars=expected_bars,
        missing_bars=missing_bars,
        duplicates=duplicates,
        invalid_ohlc=invalid_ohlc,
        zero_volume=zero_volume,
        gaps=gaps,
        first_ts=day.index[0].isoformat(),
        last_ts=day.index[-1].isoformat(),
        score=round(score, 2),
        warnings=warnings,
    )


def check_csv(
    path: str | Path,
    symbol: str,
    start: Optional[Any] = None,
    end: Optional[Any] = None,
    interval_min: int = 1,
) -> QualityReport:
    frame = pd.read_csv(path)
    if frame.empty:
        return check_bars(frame, symbol=symbol, source=f"csv:{path}")
    if "ts" in frame.columns:
        frame["ts"] = pd.to_datetime(frame["ts"], utc=True).dt.tz_convert(TAIPEI)
        if start is not None:
            frame = frame[frame["ts"] >= pd.Timestamp(start, tz=TAIPEI)]
        if end is not None:
            frame = frame[frame["ts"] <= pd.Timestamp(end, tz=TAIPEI) + pd.Timedelta(days=1)]
    return check_bars(frame, symbol=symbol, source=f"csv:{path}", interval_min=interval_min)
