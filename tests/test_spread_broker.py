"""SpreadBroker 單元測試（mock broker，驗證兩腿編排 + legging 防護）。

用法：python -m pytest tests/test_spread_broker.py -q
"""

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tw_futures.broker.base import Broker, OrderRejected
from tw_futures.broker.spread_broker import LegOrder, SpreadBroker
from tw_futures.contracts import ContractSpec
from tw_futures.models import Fill, Side


class MockBroker(Broker):
    def __init__(self, fail_on: str | None = None):
        super().__init__()
        self.orders = []           # (underlying, side, qty, reason)
        self.fail_on = fail_on    # 這個 underlying 下單會失敗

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

    def place_market_order(self, spec, side, qty, ref_price, ts=None, reason=""):
        if spec.underlying == self.fail_on:
            raise OrderRejected(f"{spec.underlying} 委託被拒（模擬）")
        self.orders.append((spec.underlying, side.value, qty, reason))
        return Fill(symbol=spec.underlying, side=side, qty=qty, price=100.0,
                    ts=datetime.now(), reason=reason)


def _spec(name):
    return ContractSpec(underlying=name, multiplier=1.0)


def test_normal_two_legs():
    tx, sg = MockBroker(), MockBroker()
    f1, f2 = SpreadBroker().place_pair(
        LegOrder(tx, _spec("TXF"), 1, Side.SELL),
        LegOrder(sg, _spec("MTWN"), 18, Side.BUY),
        reason="entry_short",
    )
    assert (f1.symbol, f2.symbol) == ("TXF", "MTWN")
    assert tx.orders == [("TXF", "sell", 1, "entry_short:leg1")]
    assert sg.orders == [("MTWN", "buy", 18, "entry_short:leg2")]


def test_legging_protection():
    tx = MockBroker()
    sg = MockBroker(fail_on="MTWN")  # 第二腿失敗
    try:
        SpreadBroker().place_pair(
            LegOrder(tx, _spec("TXF"), 1, Side.SELL),
            LegOrder(sg, _spec("MTWN"), 18, Side.BUY),
            reason="entry_short",
        )
        raise AssertionError("應拋 OrderRejected")
    except OrderRejected:
        pass
    assert tx.orders == [
        ("TXF", "sell", 1, "entry_short:leg1"),
        ("TXF", "buy", 1, "legging-close"),
    ]
