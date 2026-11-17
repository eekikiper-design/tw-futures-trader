"""CVaR / tail-risk sizing research。"""

from __future__ import annotations

import numpy as np
import pandas as pd


def historical_cvar(returns: pd.Series, window: int = 60, level: float = 0.05) -> pd.Series:
    """Rolling historical CVaR（正數 = 預期尾端損失）。"""
    def _cvar(x: np.ndarray) -> float:
        q = np.quantile(x, level)
        tail = x[x <= q]
        return float(-tail.mean()) if len(tail) else float(-q)
    return returns.rolling(window, min_periods=max(10, window // 2)).apply(_cvar, raw=True)


def cvar_scale(returns: pd.Series, target_cvar: float, window: int = 60, level: float = 0.05) -> pd.Series:
    cvar = historical_cvar(returns, window, level)
    scale = (target_cvar / cvar.replace(0, np.nan)).clip(upper=1.0)
    return scale.shift(1).fillna(1.0)


def tail_stats(returns: pd.Series, level: float = 0.05) -> dict:
    x = returns.dropna()
    q = float(x.quantile(level))
    tail = x[x <= q]
    return {"cvar": float(-tail.mean()) if len(tail) else 0.0, "worst_day": float(x.min()) if len(x) else 0.0}
