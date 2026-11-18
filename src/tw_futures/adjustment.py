"""股票期貨契約調整：讀取調整事件並對連續合約做後向調整（back-adjust）。"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

import pandas as pd

PRICE_COLS = ["open", "high", "low", "close", "adj_close"]


def load_adjustments(path: str | Path = "data/contract_adj/contract_adj.csv") -> pd.DataFrame:
    p = Path(path)
    if not p.exists():
        return pd.DataFrame()
    return pd.read_csv(p, dtype={"stock_id": str, "contract": str})


def adjustment_dates(symbol: str, contract_code: str, path: str | Path = "data/contract_adj/contract_adj.csv") -> List[pd.Timestamp]:
    frame = load_adjustments(path)
    if frame.empty:
        return []
    code = str(contract_code).strip()
    symbol = str(symbol).strip()
    out = []
    for _, row in frame.iterrows():
        if str(row.get("stock_id", "")).strip() != symbol:
            continue
        derived = str(row.get("contract", "")).strip() + "F"
        if derived != code and str(row.get("contract", "")).strip() != code:
            continue
        d = str(row.get("adjustment_date", "")).strip()
        if len(d) == 8:
            out.append(pd.Timestamp(d))
    return sorted(set(out))


def back_adjust(df: pd.DataFrame, dates: List[pd.Timestamp]) -> pd.DataFrame:
    if not dates:
        return df.copy()
    out = df.copy()
    cols = [c for c in PRICE_COLS if c in out.columns]
    for c in cols:
        out[c] = out[c].astype(float)
    for d in sorted(dates):
        if d not in out.index:
            continue
        before = out.index[out.index < d]
        if len(before) == 0:
            continue
        prev = before[-1]
        close_before = float(out.loc[prev, "close"])
        close_after = float(out.loc[d, "close"])
        if close_before <= 0 or close_after <= 0 or abs(close_before - close_after) < 1e-9:
            continue
        ratio = close_after / close_before
        out.loc[before, cols] = out.loc[before, cols] * ratio
    return out
