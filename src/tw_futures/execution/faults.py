"""Fault injection for execution boundary testing."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from ..broker.base import Broker, BrokerError
from ..contracts import ContractSpec
from ..models import Side


class FaultInjector:
    def __init__(self, broker: Broker, drop: bool = False, timeout: bool = False) -> None:
        self.broker = broker
        self.drop = drop
        self.timeout = timeout
        self.calls = 0

    def place_market_order(self, spec: ContractSpec, side: Side, qty: int, ref_price: float, ts: Optional[datetime] = None, reason: str = "", reduce_only: bool = False):
        self.calls += 1
        if self.drop:
            raise BrokerError("injected: order drop")
        if self.timeout:
            raise TimeoutError("injected: order timeout")
        return self.broker.place_market_order(spec, side, qty, ref_price, ts, reason, reduce_only=reduce_only)

    def describe(self) -> str:
        return f"FaultInjector({self.broker.describe()})"
