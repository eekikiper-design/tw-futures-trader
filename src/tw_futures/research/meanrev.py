"""指數均值回歸 + 嚴格 ATR 停損（無 lookahead）。"""

from __future__ import annotations

import numpy as np
import pandas as pd


def zscore(df: pd.DataFrame, window: int = 20) -> pd.Series:
    sma = df.close.rolling(window, min_periods=window).mean()
    std = df.close.rolling(window, min_periods=window).std()
    return (df.close - sma) / std


def atr(df: pd.DataFrame, window: int = 14) -> pd.Series:
    prev = df.close.shift(1)
    tr = pd.concat([df.high - df.low, (df.high - prev).abs(), (df.low - prev).abs()], axis=1).max(axis=1)
    return tr.rolling(window, min_periods=window).mean()


def meanrev_position(df: pd.DataFrame, entry: float = 2.0, exit_: float = 0.0, stop_mult: float = 2.0, atr_window: int = 14, z_window: int = 20) -> pd.Series:
    z = zscore(df, z_window).shift(1)
    a = atr(df, atr_window).shift(1)
    close = df.close.shift(1)
    pos = 0; entry_price = np.nan; out = []
    for i in range(len(df)):
        zi = z.iloc[i]; ci = close.iloc[i]; ai = a.iloc[i]
        if pd.isna(zi) or pd.isna(ci):
            out.append(0); continue
        if pos == 0:
            if zi <= -entry:
                pos = 1; entry_price = ci
            elif zi >= entry:
                pos = -1; entry_price = ci
        elif pos == 1:
            if zi >= exit_ or (np.isfinite(ai) and ci <= entry_price - stop_mult * ai):
                pos = 0
        elif pos == -1:
            if zi <= exit_ or (np.isfinite(ai) and ci >= entry_price + stop_mult * ai):
                pos = 0
        out.append(pos)
    return pd.Series(out, index=df.index, dtype=float).shift(1).fillna(0.0)
