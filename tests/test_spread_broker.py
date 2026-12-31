"""SpreadBroker 單元測試（mock broker，驗證兩腿編排 + legging 防護）。

用法：python -m pytest tests/test_spread_broker.py -q
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tw_futures.broker.base import Broker, BrokerError, OrderRejected
from tw_futures.broker.spread_broker import LegOrder, SpreadBroker, SpreadExecutionError
from tw_futures.contracts import ContractSpec
from tw_futures.models import Fill, Side


class MockBroker(Broker):
    def __init__(self, *outcomes):
        super().__init__()
        self.orders = []  # all attempts, including requests that raise
        self.outcomes = list(outcomes)

    @property
    def positions(self):
        return {}

    @property
    def equity(self):
        return 0.0

    @property
    def margin_used(self):
        return 0.0

    @property
    def realized_pnl(self):
        return 0.0

    def place_market_order(self, spec, side, qty, ref_price, ts=None, reason="", reduce_only=False):
        self.orders.append((spec.underlying, side.value, qty, reason))
        outcome = self.outcomes.pop(0) if self.outcomes else qty
        if isinstance(outcome, Exception):
            raise outcome
        if type(outcome) is int:
            return Fill(symbol=spec.underlying, side=side, qty=outcome, price=100.0,
                        ts=datetime.now(), reason=reason)
        return outcome


def _spec(name):
    return ContractSpec(underlying=name, multiplier=1.0)


def _legs(tx, sg):
    return LegOrder(tx, _spec("TXF"), 2, Side.SELL), LegOrder(sg, _spec("MTWN"), 18, Side.BUY)


def test_normal_two_legs():
    tx, sg = MockBroker(), MockBroker()
    f1, f2 = SpreadBroker().place_pair(*_legs(tx, sg), reason="entry_short")
    assert (f1.symbol, f1.qty, f2.symbol, f2.qty) == ("TXF", 2, "MTWN", 18)
    assert tx.orders == [("TXF", "sell", 2, "entry_short:leg1")]
    assert sg.orders == [("MTWN", "buy", 18, "entry_short:leg2")]


@pytest.mark.parametrize("first_fill, leg2_status", [(1, "not_sent"), (2, "rejected")])
def test_terminal_entry_failure_compensates_only_confirmed_first_fill(first_fill, leg2_status):
    tx, sg = MockBroker(first_fill), MockBroker(OrderRejected("final zero fill"))
    with pytest.raises(SpreadExecutionError) as exc:
        SpreadBroker(terminal_order_outcomes=True).place_pair(*_legs(tx, sg), reason="entry_short")

    incident = exc.value.incident
    assert incident.operation == "entry"
    assert incident.first.confirmed_qty == first_fill
    assert incident.second.status == leg2_status
    assert incident.compensation.status == "filled"
    assert incident.remaining_qty == (0, 0)
    assert tx.orders == [
        ("TXF", "sell", 2, "entry_short:leg1"),
        ("TXF", "buy", first_fill, "legging-close"),
    ]
    assert len(sg.orders) == int(leg2_status != "not_sent")


@pytest.mark.parametrize("outcome, status, known, terminal", [
    (BrokerError("submission response lost"), "unknown", 0, True),
    (TimeoutError("no response"), "unknown", 0, True),
    (OrderRejected("cancel request sent, no visible executions"), "rejected", 0, False),
    (8, "partial", 8, False),
    (None, "unknown", 0, True),
    (0, "unknown", 0, True),
    (19, "unknown", 0, True),
    (Fill("WRONG", Side.BUY, 18, 100.0, datetime.now()), "unknown", 0, True),
    (Fill("MTWN", Side.SELL, 18, 100.0, datetime.now()), "unknown", 0, True),
])
def test_second_leg_ambiguity_preserves_first_fill_without_compensating(outcome, status, known, terminal):
    tx, sg = MockBroker(), MockBroker(outcome)
    with pytest.raises(SpreadExecutionError) as exc:
        SpreadBroker(terminal_order_outcomes=terminal).place_pair(*_legs(tx, sg))

    incident = exc.value.incident
    assert incident.second.status == status
    assert incident.second.confirmed_qty == known
    assert incident.remaining_qty == (-2, None)
    assert incident.known_remaining_qty == (-2, known)
    assert incident.compensation is None
    assert len(tx.orders) == len(sg.orders) == 1
    if isinstance(outcome, Exception):
        assert exc.value.__cause__ is outcome
    if isinstance(outcome, Fill):
        assert incident.second.fill is outcome  # retained but not treated as confirmed


@pytest.mark.parametrize("outcome, status, known", [
    (1, "partial", -1),
    (BrokerError("lost first response"), "unknown", 0),
])
def test_unsettled_first_leg_stops_before_sending_second(outcome, status, known):
    tx, sg = MockBroker(outcome), MockBroker()
    with pytest.raises(SpreadExecutionError) as exc:
        SpreadBroker().place_pair(*_legs(tx, sg))

    incident = exc.value.incident
    assert incident.first.status == status
    assert incident.second.status == "not_sent"
    assert incident.remaining_qty == (None, 0)
    assert incident.known_remaining_qty == (known, 0)
    assert incident.compensation is None
    assert len(tx.orders) == 1
    assert sg.orders == []


def test_terminal_second_partial_is_not_pair_success_or_automatically_unwound():
    tx, sg = MockBroker(), MockBroker(9)  # half of leg2, not automatically ratio-resized
    with pytest.raises(SpreadExecutionError) as exc:
        SpreadBroker(terminal_order_outcomes=True).place_pair(*_legs(tx, sg))

    incident = exc.value.incident
    assert incident.second.status == "partial"
    assert incident.remaining_qty == (-2, 9)
    assert incident.compensation is None
    assert len(tx.orders) == len(sg.orders) == 1


@pytest.mark.parametrize("outcome, expected_status, remaining, known", [
    (OrderRejected("rollback refused"), "rejected", -2, -2),
    (1, "partial", -1, -1),
    (BrokerError("rollback response lost"), "unknown", None, -2),
    (3, "unknown", None, -2),
])
def test_compensation_failure_or_partial_does_not_report_flat(outcome, expected_status, remaining, known):
    tx, sg = MockBroker(2, outcome), MockBroker(OrderRejected("final zero fill"))
    with pytest.raises(SpreadExecutionError, match="rejected") as exc:
        SpreadBroker(terminal_order_outcomes=True).place_pair(*_legs(tx, sg))

    incident = exc.value.incident
    assert incident.compensation.status == expected_status
    assert incident.remaining_qty == (remaining, 0)
    assert incident.known_remaining_qty == (known, 0)
    assert len(tx.orders) == 2  # never retry automatically
    assert len(sg.orders) == 1
    if isinstance(outcome, Exception):
        assert incident.compensation.error is outcome


@pytest.mark.parametrize("outcome, remaining, known", [
    (OrderRejected("final zero fill"), 18, 18),
    (8, 10, 10),
    (BrokerError("second close response lost"), None, 18),
])
def test_close_second_failure_never_reopens_first(outcome, remaining, known):
    tx, sg = MockBroker(), MockBroker(outcome)
    with pytest.raises(SpreadExecutionError) as exc:
        SpreadBroker(terminal_order_outcomes=True).close_pair(*_legs(tx, sg), reason="exit")

    incident = exc.value.incident
    assert incident.operation == "close"
    assert incident.remaining_qty == (0, remaining)
    assert incident.known_remaining_qty == (0, known)
    assert incident.compensation is None
    assert tx.orders == [("TXF", "buy", 2, "exit:close:leg1")]
    assert sg.orders == [("MTWN", "sell", 18, "exit:close:leg2")]


def test_first_close_partial_stops_without_reopening_or_sizing_second():
    tx, sg = MockBroker(1), MockBroker()
    with pytest.raises(SpreadExecutionError) as exc:
        SpreadBroker(terminal_order_outcomes=True).close_pair(*_legs(tx, sg))

    assert exc.value.incident.remaining_qty == (-1, 18)
    assert exc.value.incident.compensation is None
    assert len(tx.orders) == 1
    assert sg.orders == []


def test_normal_close_pair_reverses_both_sides():
    tx, sg = MockBroker(), MockBroker()
    f1, f2 = SpreadBroker().close_pair(*_legs(tx, sg), reason="exit")
    assert (f1.side, f1.qty, f2.side, f2.qty) == (Side.BUY, 2, Side.SELL, 18)
    assert tx.orders == [("TXF", "buy", 2, "exit:close:leg1")]
    assert sg.orders == [("MTWN", "sell", 18, "exit:close:leg2")]


@pytest.mark.parametrize("method", ["place_pair", "close_pair"])
@pytest.mark.parametrize("qty, side, symbol, ref_price", [
    (0, Side.BUY, "MTWN", 0.0),
    (True, Side.BUY, "MTWN", 0.0),
    (1.5, Side.BUY, "MTWN", 0.0),
    (18, "buy", "MTWN", 0.0),
    (18, Side.BUY, "", 0.0),
    (18, Side.BUY, "MTWN", float("nan")),
])
def test_local_preflight_validates_second_leg_before_sending_first(method, qty, side, symbol, ref_price):
    tx, sg = MockBroker(), MockBroker()
    first, _ = _legs(tx, sg)
    with pytest.raises(ValueError):
        getattr(SpreadBroker(), method)(
            first, LegOrder(sg, _spec(symbol), qty, side), ref_price_second=ref_price,
        )
    assert tx.orders == sg.orders == []
