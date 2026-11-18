"""波動壓縮突破（squeeze breakout）。訊號只用 t-1 以前資訊。"""

from __future__ import annotations

import numpy as np
import pandas as pd


def squeeze_flag(df: pd.DataFrame, window: int = 20, lookback: int = 120, q: float = 0.20) -> pd.Series:
    std = df.close.rolling(window, min_periods=window).std()
    thr = std.rolling(lookback, min_periods=lookback).quantile(q)
    return std < thr


def breakout_signals(df: pd.DataFrame, n: int = 20) -> tuple[pd.Series, pd.Series]:
    hi = df.high.rolling(n, min_periods=n).max().shift(1)
    lo = df.low.rolling(n, min_periods=n).min().shift(1)
    return df.close > hi, df.close < lo


def squeeze_position(df: pd.DataFrame, entry_n: int = 20, exit_n: int = 10, q: float = 0.20) -> pd.Series:
    long_b, short_b = breakout_signals(df, entry_n)
    sq = squeeze_flag(df, q=q)
    enter_long = long_b & sq
    enter_short = short_b & sq
    exit_long = df.close < df.low.rolling(exit_n, min_periods=exit_n).min().shift(1)
    exit_short = df.close > df.high.rolling(exit_n, min_periods=exit_n).max().shift(1)
    pos = 0; out = []
    for i in range(len(df)):
        if pos == 0:
            if enter_long.iloc[i]: pos = 1
            elif enter_short.iloc[i]: pos = -1
        elif pos == 1 and exit_long.iloc[i]:
            pos = 0
        elif pos == -1 and exit_short.iloc[i]:
            pos = 0
        out.append(pos)
    return pd.Series(out, index=df.index, dtype=float).shift(1).fillna(0.0)
