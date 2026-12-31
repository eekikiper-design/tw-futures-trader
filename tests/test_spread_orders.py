"""spread_orders 映射單元測試：evaluate 輸出 → LegOrder/LegDepth。"""
from types import SimpleNamespace

from tw_futures.broker.spread_orders import build_spread3_legs
from tw_futures.models import Side


def _broker(name):
    return SimpleNamespace(name=name)


def _book(bid, ask, bid_size, ask_size):
    return SimpleNamespace(bid=bid, ask=ask, bid_size=bid_size, ask_size=ask_size)


def _prices(action="buy"):
    return {
        "txf_code": "TXFA7", "twn_code": "TWN.2701", "mtwn_code": "MTWN.2701",
        "exec_qty": {"txf": 1, "twn": 1, "mtwn": 8},
        "txf": 39000.0, "twn": 3300.0, "mtwn": 3300.0,
    }


def _books():
    return {
        "TXFA7": _book(38900.0, 38910.0, 5, 4),
        "TWN.2701": _book(3304.0, 3305.0, 3, 1),
        "MTWN.2701": _book(3304.5, 3305.25, 5, 3),
    }


def test_long_spread_buys_txf_sells_twn_mtwn():
    legs, depths = build_spread3_legs(_prices("buy"), _books(), "buy",
                                      _broker("txf"), _broker("twn"), _broker("mtwn"))
    sides = [(l.spec.underlying, l.side, l.qty) for l in legs]
    assert sides == [("TXFA7", Side.BUY, 1),
                     ("TWN.2701", Side.SELL, 1),
                     ("MTWN.2701", Side.SELL, 8)]


def test_short_spread_sells_txf_buys_twn_mtwn():
    legs, _ = build_spread3_legs(_prices("sell"), _books(), "sell",
                                 _broker("txf"), _broker("twn"), _broker("mtwn"))
    sides = [(l.spec.underlying, l.side, l.qty) for l in legs]
    assert sides == [("TXFA7", Side.SELL, 1),
                     ("TWN.2701", Side.BUY, 1),
                     ("MTWN.2701", Side.BUY, 8)]


def test_depths_carry_full_book():
    _, depths = build_spread3_legs(_prices(), _books(), "buy",
                                   _broker("txf"), _broker("twn"), _broker("mtwn"))
    assert depths[0].best_bid == 38900.0 and depths[0].ask_size == 4
    assert depths[1].bid_size == 3 and depths[1].ask_size == 1
    assert depths[2].bid_size == 5 and depths[2].ask_size == 3


def test_missing_book_raises():
    books = _books()
    del books["MTWN.2701"]
    try:
        build_spread3_legs(_prices(), books, "buy",
                           _broker("txf"), _broker("twn"), _broker("mtwn"))
        assert False, "應拋錯"
    except ValueError as exc:
        assert "MTWN.2701" in str(exc)
