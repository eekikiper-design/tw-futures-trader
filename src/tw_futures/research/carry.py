"""Carry / roll-yield research（Phase 6）。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


def load_term(code: str, data_dir: str | Path = "data/taifex/index") -> pd.DataFrame:
    path = Path(data_dir) / f"{code}_term.csv"
    df = pd.read_csv(path, parse_dates=["date", "expiry"]).sort_values(["date", "expiry"])
    if df.empty:
        raise ValueError(f"empty term structure: {path}")
    return df


def roll_yield(term: pd.DataFrame) -> pd.Series:
    out = {}
    for day, g in term.groupby("date"):
        g = g.sort_values("expiry")
        if len(g) < 2:
            continue
        near, nxt = g.iloc[0], g.iloc[1]
        days = (nxt.expiry - near.expiry).days
        if days <= 0 or near.close <= 0:
            continue
        out[day] = float((near.close - nxt.close) / near.close * 365.0 / days)
    return pd.Series(out).sort_index()


def carry_position(term: pd.DataFrame, ret: pd.Series, target_vol: float = 0.15, threshold: float = 0.0) -> pd.Series:
    roll = roll_yield(term)
    signal = pd.Series(0.0, index=roll.index)
    signal[roll > threshold] = 1.0
    signal[roll < -threshold] = -1.0
    vol = ret.reindex(roll.index).rolling(20).std() * np.sqrt(252)
    scale = (target_vol / vol).clip(upper=1.0).shift(1).fillna(0.0)
    return (signal * scale).clip(-1.0, 1.0).shift(1).fillna(0.0)
