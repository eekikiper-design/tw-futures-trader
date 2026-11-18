"""交易人部位限制（接 data/reference/position_limit_equity.csv）。"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, Optional

import pandas as pd

_CACHE: Dict[str, Optional[int]] = {}
_LOADED = False


def load_individual_limits(path: str | Path = "data/reference/position_limit_equity.csv") -> Dict[str, int]:
    p = Path(path)
    if not p.exists():
        return {}
    frame = pd.read_csv(p)
    out: Dict[str, int] = {}
    for _, row in frame.iterrows():
        code = str(row.get("StockCode", "")).strip()
        if not code:
            continue
        v = row.get("Individual")
        if pd.isna(v):
            continue
        try:
            out[code] = int(float(v))
        except (TypeError, ValueError):
            continue
    return out


def individual_limit_shares(stock_code: str, path: str | Path = "data/reference/position_limit_equity.csv") -> Optional[int]:
    global _CACHE, _LOADED  # noqa: PLW0603
    if not _LOADED:
        _CACHE = load_individual_limits(path)
        _LOADED = True
    return _CACHE.get(str(stock_code).strip())


def position_limit_contracts(stock_code: str, multiplier: float, path: str | Path = "data/reference/position_limit_equity.csv") -> Optional[int]:
    shares = individual_limit_shares(stock_code, path)
    if shares is None or multiplier <= 0:
        return None
    return int(math.floor(shares / multiplier))
