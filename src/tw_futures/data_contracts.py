"""Canonical data contracts（Phase 1）。

目的：讓不同資料源（Shioaji/FinMind/TAIFEX/CSV）先正規化成同一 schema，
再進入 research/backtest/execution。這層不依賴 broker 或 dashboard。
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping

from .contracts import ContractSpec

SCHEMA_VERSION = "1.0"


class ContractError(ValueError):
    """Canonical contract 驗證失敗。"""


@dataclass(frozen=True)
class BarRecord:
    symbol: str
    ts: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    interval: str = "1d"
    source: str = ""

    def __post_init__(self) -> None:
        if not self.symbol:
            raise ContractError("bar.symbol 不可為空")
        if self.ts.tzinfo is None:
            raise ContractError(f"bar.ts 必須是 tz-aware: {self.symbol}@{self.ts}")
        if self.high < self.low:
            raise ContractError(f"bar high < low: {self.symbol}@{self.ts}")
        if min(self.open, self.high, self.low, self.close) <= 0:
            raise ContractError(f"bar price <= 0: {self.symbol}@{self.ts}")
        if self.volume < 0:
            raise ContractError(f"bar volume < 0: {self.symbol}@{self.ts}")

    def to_dict(self) -> Dict[str, Any]:
        out = asdict(self)
        out["ts"] = self.ts.isoformat()
        out["schema_version"] = SCHEMA_VERSION
        return out


@dataclass(frozen=True)
class CanonicalContract:
    symbol: str
    contract_code: str
    expiry: str
    multiplier: float
    tick: float
    currency: str = "TWD"
    source: str = ""

    def __post_init__(self) -> None:
        if not self.symbol or not self.contract_code:
            raise ContractError("contract symbol/code 不可為空")
        if self.multiplier <= 0 or self.tick <= 0:
            raise ContractError(f"contract multiplier/tick 必須 > 0: {self.contract_code}")

    def to_dict(self) -> Dict[str, Any]:
        out = asdict(self)
        out["schema_version"] = SCHEMA_VERSION
        return out


@dataclass
class ExperimentManifest:
    experiment_id: str
    created_at: str
    git_commit: str = ""
    data_version: str = ""
    data_fingerprint: str = ""
    params: Dict[str, Any] = field(default_factory=dict)
    costs: Dict[str, Any] = field(default_factory=dict)
    universe: List[str] = field(default_factory=list)
    notes: str = ""
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.experiment_id:
            raise ContractError("experiment_id 不可為空")
        if not self.created_at:
            raise ContractError("created_at 不可為空")

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def write(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        return p


_BAR_ALIASES = {
    "ts": "ts", "timestamp": "ts", "date": "ts", "交易日期": "ts",
    "open": "open", "開盤價": "open",
    "high": "high", "max": "high", "最高價": "high",
    "low": "low", "min": "low", "最低價": "low",
    "close": "close", "收盤價": "close",
    "volume": "volume", "成交量": "volume", "Trading_Volume": "volume",
}


def _pick(row: Mapping[str, Any], aliases: Iterable[str]) -> Any:
    for key in aliases:
        if key in row:
            value = row[key]
            if value is None or value in ("", "-", "--"):
                return None
            return value
    return None


def normalize_bar_record(row: Mapping[str, Any], symbol: str, interval: str, source: str) -> BarRecord:
    ts_raw = _pick(row, ("ts", "timestamp", "date", "交易日期"))
    if ts_raw is None:
        raise ContractError(f"bar missing timestamp: {symbol}")
    ts = datetime.fromisoformat(str(ts_raw).replace("/", "-"))
    if ts.tzinfo is None:
        from zoneinfo import ZoneInfo
        ts = ts.replace(tzinfo=ZoneInfo("Asia/Taipei"))
    values = {}
    for canonical, aliases in {
        "open": ("open", "開盤價"), "high": ("high", "max", "最高價"),
        "low": ("low", "min", "最低價"), "close": ("close", "收盤價"),
        "volume": ("volume", "成交量", "Trading_Volume"),
    }.items():
        raw = _pick(row, aliases)
        if raw is None:
            raise ContractError(f"bar missing {canonical}: {symbol}@{ts}")
        try:
            values[canonical] = float(str(raw).replace(",", ""))
        except ValueError as exc:
            raise ContractError(f"bar invalid {canonical}: {symbol}@{ts}: {raw!r}") from exc
    return BarRecord(symbol=symbol, ts=ts, interval=interval, source=source, **values)


def normalize_bars(rows: Iterable[Mapping[str, Any]], symbol: str, interval: str = "1d", source: str = "") -> List[BarRecord]:
    records = [normalize_bar_record(r, symbol, interval, source) for r in rows]
    records.sort(key=lambda r: r.ts)
    return records


def normalize_contract_record(row: Mapping[str, Any]) -> ContractSpec:
    def need(*keys: str) -> Any:
        for key in keys:
            if key in row and row[key] not in (None, ""):
                return row[key]
        raise ContractError(f"contract missing one of {keys}")

    return CanonicalContract(
        symbol=str(need("symbol", "stock_id")),
        contract_code=str(need("contract_code", "code", "契約")),
        expiry=str(need("expiry", "到期月份(週別)", "contract_date")),
        multiplier=float(need("multiplier", "multiplier_twd")),
        tick=float(need("tick", "tick_points")),
        source=str(row.get("source", "")),
    )
