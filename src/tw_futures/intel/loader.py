"""intel 用的日線載入。"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Dict

import pandas as pd

from ..research import SectorRegistry


def load_daily_frame(symbol: str, bars_dir: Path, start: date, end: date) -> pd.DataFrame:
    path = bars_dir / f"{symbol}.csv"
    if not path.exists():
        raise FileNotFoundError(path)
    frame = pd.read_csv(path, usecols=["ts", "close", "volume"])
    frame["ts"] = pd.to_datetime(frame["ts"])
    frame = frame[
        (frame.ts.dt.time >= pd.Timestamp("08:45").time())
        & (frame.ts.dt.time <= pd.Timestamp("13:45").time())
    ]
    frame = frame[(frame.ts.dt.date >= start) & (frame.ts.dt.date <= end)]
    frame["day"] = frame.ts.dt.date
    daily = frame.groupby("day").agg(
        close=("close", "last"),
        volume=("volume", "sum"),
        bars=("close", "size"),
    )
    daily.index = pd.to_datetime(daily.index)
    daily = daily[daily["bars"] >= 60]
    return daily[["close", "volume"]]


def load_registry_bars(
    registry: SectorRegistry, bars_dir: Path, start: date, end: date
) -> Dict[str, pd.DataFrame]:
    bars: Dict[str, pd.DataFrame] = {}
    for sector in registry.all():
        for member in sector.members:
            if member.symbol in bars:
                continue
            try:
                bars[member.symbol] = load_daily_frame(member.symbol, bars_dir, start, end)
            except FileNotFoundError:
                continue
    return bars
