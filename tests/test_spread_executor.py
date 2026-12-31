"""SpreadExecutor 測試：mock 3 腿 broker，驗證下單方向與成交。"""
from datetime import datetime
from types import SimpleNamespace

from tw_futures.execution.spread_executor import SpreadExecutor
from tw_futures.models import Fill, Side


class FakeBroker:
    def __init__(self, name):
        self.name = name
        self.orders = []

    def place_market_order(self, spec, side, qty, ref_price, ts=None, reason="", reduce_only=False):
        self.orders.append((spec.underlying, side, qty, reduce_only))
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


def _make():
    txf, twn, mtwn = FakeBroker("txf"), FakeBroker("twn"), FakeBroker("mtwn")
    return SpreadExecutor(txf, twn, mtwn), txf, twn, mtwn


def test_long_entry_fills_three_legs():
    ex, txf, twn, mtwn = _make()
    fills, incident = ex.execute(_prices(), _books(), "buy", reason="entry")
    assert incident is None
    assert sorted(f.symbol for f in fills) == ["MTWN.2701", "TWN.2701", "TXFA7"]
    assert txf.orders == [("TXFA7", Side.BUY, 1, False)]
    assert twn.orders == [("TWN.2701", Side.SELL, 1, False)]
    assert mtwn.orders == [("MTWN.2701", Side.SELL, 8, False)]


def test_short_entry_sells_txf_buys_others():
    ex, txf, twn, mtwn = _make()
    ex.execute(_prices(), _books(), "sell", reason="entry")
    assert txf.orders == [("TXFA7", Side.SELL, 1, False)]
    assert twn.orders == [("TWN.2701", Side.BUY, 1, False)]
    assert mtwn.orders == [("MTWN.2701", Side.BUY, 8, False)]
