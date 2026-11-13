"""資料層共用介面與 K 線工具。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date, time
from typing import Optional

import numpy as np
import pandas as pd

from ..constants import DAY_SESSION_END, DAY_SESSION_START, TAIPEI
from ..contracts import ContractSpec


class DataError(RuntimeError):
    """資料取得或格式錯誤。"""


BARS_COLUMNS = ["open", "high", "low", "close", "volume"]


def empty_bars() -> pd.DataFrame:
    return pd.DataFrame(
        {col: pd.Series(dtype="float64") for col in BARS_COLUMNS},
        index=pd.DatetimeIndex([], name="ts"),
    )


def normalize_bars(df: pd.DataFrame) -> pd.DataFrame:
    """把任意來源的 K 線整理成標準格式。

    標準格式：index = tz-aware Asia/Taipei 的 DatetimeIndex（右標記），
    columns = open/high/low/close/volume（float）。
    """
    if df is None or len(df) == 0:
        return empty_bars()

    frame = df.copy()

    # 允許 ts 放在欄位
    if not isinstance(frame.index, pd.DatetimeIndex):
        for candidate in ("ts", "datetime", "time", "date"):
            if candidate in frame.columns:
                frame = frame.set_index(candidate)
                break
        else:
            raise DataError("K 線資料缺少時間索引（需為 DatetimeIndex 或 ts 欄位）")

    missing = [c for c in BARS_COLUMNS if c not in frame.columns]
    if missing:
        raise DataError(f"K 線資料缺少欄位：{missing}")

    frame = frame[BARS_COLUMNS].copy()
    for col in BARS_COLUMNS:
        frame[col] = pd.to_numeric(frame[col], errors="coerce")

    frame = frame.dropna(subset=["open", "high", "low", "close"])
    frame["volume"] = frame["volume"].fillna(0.0)

    index = pd.DatetimeIndex(frame.index)
    if index.tz is None:
        index = index.tz_localize(TAIPEI)
    else:
        index = index.tz_convert(TAIPEI)
    frame.index = index
    frame.index.name = "ts"

    frame = frame[~frame.index.duplicated(keep="last")].sort_index()
    return frame


def filter_session(
    df: pd.DataFrame,
    start: time = DAY_SESSION_START,
    end: time = DAY_SESSION_END,
) -> pd.DataFrame:
    """只保留一般交易時段（日盤）的 K 線。"""
    if df.empty:
        return df
    minutes = df.index.hour * 60 + df.index.minute
    lo = start.hour * 60 + start.minute
    hi = end.hour * 60 + end.minute
    return df[(minutes >= lo) & (minutes <= hi)]


def resample_bars(
    df: pd.DataFrame,
    minutes: int,
    session_start: time = DAY_SESSION_START,
) -> pd.DataFrame:
    """把 1 分 K 聚合成 N 分 K（右標記，bucket 對齊開盤時間）。

    例：session_start=08:45、minutes=5 時，
        08:46–08:50 的 1 分 K → 一根標記 08:50 的 5 分 K。
    """
    if df is None or df.empty:
        return empty_bars()
    if minutes <= 1:
        return df.copy()

    frame = df.sort_index()
    offset = pd.Timedelta(
        hours=session_start.hour,
        minutes=session_start.minute,
        seconds=session_start.second,
    )
    minutes_since = (frame.index - (frame.index.normalize() + offset)).total_seconds() / 60.0
    bucket = np.ceil(minutes_since / minutes) * minutes
    mask = np.asarray(bucket > 0)
    if not mask.any():
        return empty_bars()

    sub = frame.loc[mask].copy()
    sub["__bucket"] = np.asarray(bucket)[mask].astype("int64")
    sub["__ts"] = (
        sub.index.normalize() + offset + pd.to_timedelta(sub["__bucket"], unit="m")
    )

    grouped = sub.groupby("__ts", sort=True).agg(
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
    )
    grouped.index.name = "ts"
    return grouped


class DataFeed(ABC):
    """資料源介面：回傳標準格式的 K 線 DataFrame。"""

    @abstractmethod
    def load(self, spec: ContractSpec, start: date, end: date) -> pd.DataFrame:
        raise NotImplementedError

    def describe(self) -> str:
        return self.__class__.__name__


def make_feed(config, api=None):
    """依設定建立資料源。"""
    source = config.data.source
    if source == "synthetic":
        from .synthetic import SyntheticFeed

        return SyntheticFeed(config)
    if source == "csv":
        from .csv_feed import CSVFeed

        return CSVFeed(config.data.csv_dir)
    if source == "shioaji":
        from .shioaji_feed import ShioajiDataFeed

        if api is None:
            raise DataError("shioaji 資料源需要已登入的 ShioajiSession")
        return ShioajiDataFeed(api, config)
    raise DataError(f"不支援的資料源：{source}")
