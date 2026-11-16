"""Phase 1 ports：adapter 邊界（Protocol，不依賴實作）。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Protocol, runtime_checkable


@runtime_checkable
class BarSource(Protocol):
    def bars(self, symbol: str, start: date, end: date, interval: str = "1d") -> List[Dict[str, Any]]: ...


@runtime_checkable
class ContractSource(Protocol):
    def contracts(self, asof: date) -> List[Dict[str, Any]]: ...


@runtime_checkable
class BrokerPort(Protocol):
    def submit(self, order: Dict[str, Any]) -> str: ...
    def cancel(self, broker_order_id: str) -> bool: ...
    def positions(self) -> List[Dict[str, Any]]: ...


@runtime_checkable
class RepositoryPort(Protocol):
    def save_run(self, run_id: str, payload: Dict[str, Any]) -> None: ...
    def load_run(self, run_id: str) -> Dict[str, Any]: ...
