"""Trend ensemble 研究核心（Phase 3）。

純函式：輸入 price frame，輸出 signals / positions / returns / metrics。
不依賴 scripts、broker、dashboard。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class TrendConfig:
    markets: List[str]
    target_vol: float = 0.15
    portfolio_vol: float = 0.10
    cost_bps: float = 2.0
    data_dir: str = "data/taifex/index"

    def __post_init__(self) -> None:
        if not self.markets:
            raise ValueError("markets 不可為空")
        if not 0 < self.portfolio_vol < 1 or not 0 < self.target_vol < 1:
            raise ValueError("vol targets 必須在 (0,1)")
        if self.cost_bps < 0:
            raise ValueError("cost_bps 不可為負")


def load_market_frame(path: str | Path) -> pd.DataFrame:
    df = pd.read_csv(path, parse_dates=["date"]).sort_values("date").set_index("date")
    for col in ("open", "high", "low", "close", "volume"):
        if col not in df.columns:
            raise ValueError(f"{path} 缺少 {col}")
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["open", "high", "low", "close"])
    df["ret"] = df["close"].pct_change().fillna(0.0)
    return df


def donchian_positions(df: pd.DataFrame, entry: int = 55, exit: int = 20) -> pd.Series:
    upper = df.high.rolling(entry, min_periods=entry).max().shift(1)
    lower = df.low.rolling(entry, min_periods=entry).min().shift(1)
    ex_low = df.low.rolling(exit, min_periods=exit).min().shift(1)
    ex_high = df.high.rolling(exit, min_periods=exit).max().shift(1)
    pos = 0; out = []
    for c, up, lo, xl, xh in zip(df.close, upper, lower, ex_low, ex_high):
        if pd.isna(up) or pd.isna(lo):
            out.append(0); continue
        if pos == 0:
            if c > up: pos = 1
            elif c < lo: pos = -1
        elif pos == 1 and c < xl:
            pos = 0
        elif pos == -1 and c > xh:
            pos = 0
        out.append(pos)
    return pd.Series(out, index=df.index, dtype=float).shift(1).fillna(0.0)


def tsmom_positions(df: pd.DataFrame, lookback: int = 63) -> pd.Series:
    ret = df.close / df.close.shift(lookback) - 1
    return pd.Series(np.sign(ret), index=df.index).shift(1).fillna(0.0)


def ma_positions(df: pd.DataFrame, fast: int = 20, slow: int = 60) -> pd.Series:
    f = df.close.rolling(fast).mean(); s = df.close.rolling(slow).mean()
    return pd.Series(np.where(f > s, 1.0, np.where(f < s, -1.0, 0.0)), index=df.index).shift(1).fillna(0.0)


def ensemble_components(df: pd.DataFrame) -> Dict[str, pd.Series]:
    return {
        "donchian_55_20": donchian_positions(df, 55, 20),
        "tsmom_63": tsmom_positions(df, 63),
        "tsmom_126": tsmom_positions(df, 126),
        "ma_20_60": ma_positions(df, 20, 60),
    }


def ensemble_position(df: pd.DataFrame, target_vol: float = 0.15) -> pd.Series:
    comp = ensemble_components(df)
    signal = sum(comp.values()) / len(comp)
    vol = df.ret.rolling(20).std() * np.sqrt(252)
    scale = (target_vol / vol).clip(upper=1.0).shift(1).fillna(0.0)
    return (signal * scale).clip(-1.0, 1.0)


def portfolio_returns(positions: Dict[str, pd.Series], returns: Dict[str, pd.Series], target_vol: float = 0.10, cost_bps: float = 2.0) -> pd.Series:
    if not positions:
        raise ValueError("positions 不可為空")
    P = pd.DataFrame(positions); R = pd.DataFrame(returns)
    markets = list(P.columns)
    raw = sum(P[c].fillna(0) * R[c].fillna(0) for c in markets) / len(markets)
    vol = raw.rolling(20).std() * np.sqrt(252)
    scale = (target_vol / vol).clip(upper=1.0).shift(1).fillna(0.0)
    gross = (sum(P[c].fillna(0) for c in markets) / len(markets) * scale).clip(-1.0, 1.0)
    turnover = gross.diff().abs().fillna(gross.abs())
    return raw * scale - turnover * cost_bps / 10000


def performance(net: pd.Series) -> Dict[str, float]:
    x = net.dropna(); eq = (1 + x).cumprod(); years = len(x) / 252; dd = eq / eq.cummax() - 1
    return {
        "days": float(len(x)),
        "total_return": float(eq.iloc[-1] - 1) if len(eq) else 0.0,
        "cagr": float(eq.iloc[-1] ** (1 / years) - 1) if years > 0 and len(eq) else 0.0,
        "sharpe": float(x.mean() / x.std(ddof=1) * np.sqrt(252)) if len(x) > 1 and x.std(ddof=1) > 0 else 0.0,
        "max_drawdown": float(dd.min()) if len(dd) else 0.0,
    }
