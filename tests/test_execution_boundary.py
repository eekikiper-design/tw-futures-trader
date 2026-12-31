from datetime import datetime

import pytest

from tw_futures.contracts import ContractSpec
from tw_futures.execution import ExecutionOfficer, KillSwitch, LiveTradingDisabled, OrderIntent, OrderRouter
from tw_futures.models import Fill, OrderType, Position, Side


class FakeBroker:
    def __init__(self):
        self.positions = {}
        self.orders = []

    def describe(self):
        return "fake"

    def place_market_order(self, spec, side, qty, ref_price, ts=None, reason="", reduce_only=False):
        self.orders.append((side, qty, ref_price))
        self.positions[spec.underlying] = Position(symbol=spec.underlying, qty=qty * side.sign, avg_price=ref_price, multiplier=spec.multiplier)
        return Fill(symbol=spec.underlying, side=side, qty=qty, price=ref_price, ts=ts or datetime.now().astimezone(), fee=0, tax=0, reason=reason)


def spec():
    return ContractSpec("2330", "CDF", "2026-12", 2000, 1.0)


def test_paper_router_submits():
    broker = FakeBroker(); router = OrderRouter(broker, mode="paper")
    report = router.submit(OrderIntent("2330", Side.BUY, 1), spec(), 100.0)
    assert report.accepted and report.status == "filled"
    assert broker.orders == [(Side.BUY, 1, 100.0)]


def test_live_router_rejected():
    with pytest.raises(LiveTradingDisabled):
        OrderRouter(FakeBroker(), mode="live").submit(OrderIntent("2330", Side.BUY, 1), spec(), 100.0)


def test_kill_switch_blocks(tmp_path):
    ks = KillSwitch(tmp_path / "KILL_SWITCH"); ks.activate("test")
    officer = ExecutionOfficer(OrderRouter(FakeBroker(), mode="paper"), ks)
    report = officer.submit(OrderIntent("2330", Side.BUY, 1), spec(), 100.0)
    assert not report.accepted and report.status == "blocked"


def test_reconcile_mismatch():
    broker = FakeBroker(); officer = ExecutionOfficer(OrderRouter(broker, mode="paper"), KillSwitch("/tmp/nonexistent-kill-switch"))
    officer.submit(OrderIntent("2330", Side.BUY, 1), spec(), 100.0)
    result = officer.reconcile({"2330": 2})
    assert not result["ok"] and "2330" in result["mismatches"]

from tw_futures.broker.base import BrokerError
from tw_futures.execution.faults import FaultInjector


def test_idempotent_duplicate_rejected():
    broker = FakeBroker(); router = OrderRouter(broker, mode="paper")
    intent = OrderIntent("2330", Side.BUY, 1, idempotency_key="k1")
    first = router.submit(intent, spec(), 100.0)
    second = router.submit(intent, spec(), 100.0)
    assert first.accepted and first.status == "filled"
    assert not second.accepted and second.status == "duplicate"
    assert len(broker.orders) == 1


def test_fault_injector_drop_and_timeout():
    broker = FaultInjector(FakeBroker(), drop=True)
    with pytest.raises(BrokerError):
        broker.place_market_order(spec(), Side.BUY, 1, 100.0)
    broker2 = FaultInjector(FakeBroker(), timeout=True)
    with pytest.raises(TimeoutError):
        broker2.place_market_order(spec(), Side.BUY, 1, 100.0)
