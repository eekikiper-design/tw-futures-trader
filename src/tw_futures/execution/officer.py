"""ExecutionOfficer：kill switch → router → reconciliation。"""

from __future__ import annotations

from datetime import datetime
from typing import Dict, List

from ..broker.base import Broker
from ..contracts import ContractSpec
from .kill_switch import KillSwitch
from .models import ExecutionReport, OrderIntent
from .router import OrderRouter


class ExecutionOfficer:
    def __init__(self, router: OrderRouter, kill_switch: KillSwitch | None = None) -> None:
        self.router = router
        self.kill_switch = kill_switch or KillSwitch()

    def submit(self, intent: OrderIntent, spec: ContractSpec, ref_price: float, ts: datetime | None = None) -> ExecutionReport:
        if self.kill_switch.active:
            return ExecutionReport(
                accepted=False,
                status="blocked",
                symbol=intent.symbol,
                side=intent.side,
                qty=intent.qty,
                reason=f"kill switch: {self.kill_switch.reason()}",
                ts=ts,
            )
        return self.router.submit(intent, spec, ref_price, ts)

    def reconcile(self, expected_qty: Dict[str, int]) -> Dict[str, object]:
        actual = {symbol: int(pos.qty) for symbol, pos in self.router.broker.positions.items()}
        mismatches = {symbol: {"expected": int(expected_qty.get(symbol, 0)), "actual": actual.get(symbol, 0)} for symbol in set(expected_qty) | set(actual) if int(expected_qty.get(symbol, 0)) != actual.get(symbol, 0)}
        return {"ok": not mismatches, "mismatches": mismatches, "actual": actual}

    def status(self) -> Dict[str, object]:
        return {"mode": self.router.mode, "kill_switch": self.kill_switch.active, "broker": self.router.broker.describe()}
