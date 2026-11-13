"""從 CSV 讀取 K 線。

檔名規則（依序嘗試）：
    data/bars/{股票代碼}.csv
    data/bars/{股票代碼}_{期貨代碼}.csv
    data/bars/{期貨代碼}.csv

欄位：ts,open,high,low,close,volume
    ts 可為 "2026-01-05 08:46:00" 或 ISO 格式；無時區時視為 Asia/Taipei。
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import List, Optional

import pandas as pd

from ..contracts import ContractSpec
from .base import DataError, DataFeed, filter_session, normalize_bars


class CSVFeed(DataFeed):
    def __init__(self, csv_dir: Path | str):
        self.csv_dir = Path(csv_dir)

    def describe(self) -> str:
        return f"CSVFeed({self.csv_dir})"

    def _candidates(self, spec: ContractSpec) -> List[Path]:
        names = [spec.underlying]
        if spec.product:
            names.extend(
                [f"{spec.underlying}_{spec.product}", spec.product]
            )
        return [self.csv_dir / f"{name}.csv" for name in names]

    def _find(self, spec: ContractSpec) -> Path:
        for path in self._candidates(spec):
            if path.exists():
                return path
        tried = ", ".join(str(p) for p in self._candidates(spec))
        raise DataError(f"找不到 {spec.underlying} 的 CSV（嘗試過：{tried}）")

    def load(self, spec: ContractSpec, start: date, end: date) -> pd.DataFrame:
        path = self._find(spec)
        frame = pd.read_csv(path)
        frame = normalize_bars(frame)
        frame = filter_session(frame)
        if frame.empty:
            return frame
        mask = (frame.index.date >= start) & (frame.index.date <= end)
        return frame.loc[mask]
