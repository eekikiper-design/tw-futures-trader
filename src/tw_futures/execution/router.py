"""OrderRouter：paper broker 與 live broker 的共同邊界。"""

from __future__ import annotations

from datetime import datetime

from ..broker.base import Broker
from ..contracts import ContractSpec
from .models import ExecutionReport, OrderIntent


class LiveTradingDisabled(RuntimeError):
    pass


class OrderRouter:
    def __init__(self, broker: Broker, mode: str = "paper") -> None:
        self.broker = broker
        self.mode = mode

    def submit(self, intent: OrderIntent, spec: ContractSpec, ref_price: float, ts: datetime | None = None) -> ExecutionReport:
        if self.mode != "paper":
            raise LiveTradingDisabled("Phase 5 只允許 paper execution；live 尚未接券商")
        fill = self.broker.place_market_order(
            spec=spec,
            side=intent.side,
            qty=intent.qty,
            ref_price=ref_price,
            ts=ts,
            reason=intent.reason,
        )
        return ExecutionReport(
            accepted=True,
            status="filled",
            symbol=intent.symbol,
            side=intent.side,
            qty=intent.qty,
            fill_price=fill.price,
            reason=intent.reason,
            ts=fill.ts,
            metadata={"mode": self.mode, "fee": fill.fee, "tax": fill.tax},
        )
