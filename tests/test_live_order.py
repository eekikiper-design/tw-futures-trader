"""live_order 測試：gate → SpreadExecutor 的入口。"""
from datetime import datetime
from types import SimpleNamespace

from tw_futures.execution.live_order import submit_live_spread
from tw_futures.models import Fill, Side


class FakeBroker:
    def __init__(self, name):
        self.name = name
        self.orders = []

    def place_market_order(self, spec, side, qty, ref_price, ts=None, reason="", reduce_only=False):
        self.orders.append((spec.underlying, side, qty))
        return Fill(symbol=spec.underlying, side=side, qty=qty, price=ref_price,
                    ts=ts or datetime.now().astimezone(), reason=reason)


def _book(bid, ask, bid_size, ask_size):
    return SimpleNamespace(bid=bid, ask=ask, bid_size=bid_size, ask_size=ask_size)


def _prices():
    return {
        "txf_code": "TXFA7", "twn_code": "TWN.2701", "mtwn_code": "MTWN.2701",
        "exec_qty": {"txf": 1, "twn": 1, "mtwn": 8},
    }


def _books():
    return {
        "TXFA7": _book(38900.0, 38910.0, 5, 4),
        "TWN.2701": _book(3304.0, 3305.0, 3, 1),
        "MTWN.2701": _book(3304.5, 3305.25, 5, 3),
    }


def _brokers():
    return FakeBroker("txf"), FakeBroker("twn"), FakeBroker("mtwn")


def _gate(**overrides):
    d = dict(kill_active=False, margin_sufficient=True, qty_available=True, reduce_only=False)
    d.update(overrides)
    return d


def test_gate_blocks_when_kill_active_open():
    txf, twn, mtwn = _brokers()
    fills, incident, reason = submit_live_spread(
        _prices(), _books(), "buy", txf, twn, mtwn, **_gate(kill_active=True))
    assert fills is None and incident is None
    assert "禁開新倉" in reason
    assert not txf.orders  # 沒送單


def test_gate_passes_and_fills_three_legs():
    txf, twn, mtwn = _brokers()
    fills, incident, reason = submit_live_spread(
        _prices(), _books(), "buy", txf, twn, mtwn, **_gate())
    assert reason is None and incident is None
    assert sorted(f.symbol for f in fills) == ["MTWN.2701", "TWN.2701", "TXFA7"]
    assert len(txf.orders) + len(twn.orders) + len(mtwn.orders) == 3
