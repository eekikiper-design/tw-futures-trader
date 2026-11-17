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
        self._seen: dict[str, ExecutionReport] = {}

    def submit(self, intent: OrderIntent, spec: ContractSpec, ref_price: float, ts: datetime | None = None) -> ExecutionReport:
        if self.mode != "paper":
            raise LiveTradingDisabled("Phase 5 只允許 paper execution；live 尚未接券商")
        key = intent.idempotency_key or f"{intent.symbol}:{intent.side.value}:{intent.qty}:{intent.reason}"
        if key in self._seen:
            return ExecutionReport(
                accepted=False,
                status="duplicate",
                symbol=intent.symbol,
                side=intent.side,
                qty=intent.qty,
                reason="idempotency_key already processed",
                ts=ts,
                metadata={"idempotency_key": key, "mode": self.mode},
            )
        fill = self.broker.place_market_order(
            spec=spec,
            side=intent.side,
            qty=intent.qty,
            ref_price=ref_price,
            ts=ts,
            reason=intent.reason,
        )
        report = ExecutionReport(
            accepted=True,
            status="filled",
            symbol=intent.symbol,
            side=intent.side,
            qty=intent.qty,
            fill_price=fill.price,
            reason=intent.reason,
            ts=fill.ts,
            metadata={"mode": self.mode, "fee": fill.fee, "tax": fill.tax, "idempotency_key": key},
        )
        self._seen[key] = report
        return report
