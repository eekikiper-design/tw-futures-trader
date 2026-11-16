"""Execution boundary 的 intent/report 模型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from ..models import OrderType, Side


@dataclass(frozen=True)
class OrderIntent:
    symbol: str
    side: Side
    qty: int
    order_type: OrderType = OrderType.MARKET
    limit_price: Optional[float] = None
    reason: str = ""
    idempotency_key: str = ""

    def __post_init__(self) -> None:
        if not self.symbol:
            raise ValueError("symbol 不可為空")
        if self.qty <= 0:
            raise ValueError("qty 必須 > 0")
        if self.order_type is OrderType.LIMIT and not self.limit_price:
            raise ValueError("limit order 需要 limit_price")


@dataclass
class ExecutionReport:
    accepted: bool
    status: str
    symbol: str
    side: Side
    qty: int
    broker_order_id: str = ""
    fill_price: Optional[float] = None
    reason: str = ""
    ts: Optional[datetime] = None
    metadata: dict = field(default_factory=dict)
