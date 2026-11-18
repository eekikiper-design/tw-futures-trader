"""日內策略共用元件：資料載入、重採樣、滑價、成本、績效。"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd


def load_intraday(path: str | Path) -> pd.DataFrame:
    """載入標準 1 分K CSV：datetime,open,high,low,close,volume。"""
    df = pd.read_csv(path, parse_dates=["datetime"])
    df = df.set_index("datetime").sort_index()
    return df


def resample(df: pd.DataFrame, rule: str = "5min") -> pd.DataFrame:
    o = df["open"].resample(rule).first()
    h = df["high"].resample(rule).max()
    l = df["low"].resample(rule).min()
    c = df["close"].resample(rule).last()
    v = df["volume"].resample(rule).sum()
    return pd.DataFrame({"open": o, "high": h, "low": l, "close": c, "volume": v}).dropna()


def day_session(df: pd.DataFrame, start: str = "08:45", end: str = "13:45") -> pd.DataFrame:
    return df.between_time(start, end)


def trade_stats(trades: list[dict], equity: float) -> dict:
    if not trades:
        return {"n": 0, "win_rate": 0.0, "pf": 0.0, "total_pnl": 0.0, "cagr": 0.0, "mdd": 0.0, "avg_r": 0.0}
    pnls = np.array([t["pnl"] for t in trades])
    wins = pnls[pnls > 0]; losses = pnls[pnls <= 0]
    pf = wins.sum() / abs(losses.sum()) if len(losses) and losses.sum() != 0 else float("inf")
    eq = equity + np.cumsum(pnls)
    dd = float((eq / np.maximum.accumulate(eq) - 1).min())
    return {
        "n": len(trades),
        "win_rate": float(np.mean(pnls > 0)),
        "pf": float(pf),
        "total_pnl": float(pnls.sum()),
        "mdd": dd,
        "avg_pnl": float(pnls.mean()),
    }


def apply_slippage(px: float, direction: int, ticks: int, tick_size: float) -> float:
    """進場多單買貴、空單賣低；出場相反。direction: +1 多, -1 空。"""
    return px + direction * ticks * tick_size
