"""3 腿混合下單（SpreadBroker3）測試：難腿先送、部分成交補齊/回沖、legging 回沖。"""
from datetime import datetime

from tw_futures.broker.spread_broker import LegOrder
from tw_futures.broker.spread_broker3 import LegDepth, SpreadBroker3
from tw_futures.contracts import ContractSpec
from tw_futures.models import Fill, Side


class FakeBroker:
    def __init__(self, name, fill_qty=None, error=None):
        self.name = name
        self.fill_qty = fill_qty
        self.error = error
        self.orders = []
        self.calls = 0

    def place_market_order(self, spec, side, qty, ref_price, reason="", reduce_only=False):
        self.orders.append((spec.underlying, side, qty, reason))
        if self.error:
            raise self.error
        self.calls += 1
        # 只有第一次送單會「部分成交」到 fill_qty，其後（補齊/回沖）全成交
        fq = min(self.fill_qty, qty) if (self.fill_qty is not None and self.calls == 1) else qty
        return Fill(symbol=spec.underlying, side=side, qty=fq, price=ref_price, ts=datetime.now())


def _spec(u):
    return ContractSpec(underlying=u, multiplier=1.0)


def _make():
    txf, twn, mtwn = FakeBroker("txf"), FakeBroker("twn"), FakeBroker("mtwn")
    legs = [
        LegOrder(txf, _spec("TXFA7"), 1, Side.BUY),
        LegOrder(twn, _spec("TWN.2612"), 1, Side.SELL),
        LegOrder(mtwn, _spec("MTWN.2612"), 8, Side.SELL),
    ]
    depths = [
        LegDepth(39900, 39901, 10, 10),  # TXF 深
        LegDepth(3370, 3371, 10, 10),    # TWN 深
        LegDepth(3370, 3371, 3, 3),      # MTWN 薄（最難，8/3=2.67）
    ]
    return txf, twn, mtwn, legs, depths


def test_full_fill_all_three_and_hard_leg_first():
    txf, twn, mtwn, legs, depths = _make()
    fills, incident = SpreadBroker3().place_entry(legs, depths)
    assert incident is None
    assert len(fills) == 3
    assert mtwn.orders[0][0] == "MTWN.2612"  # 最難腿先送


def test_partial_below_threshold_unwinds():
    txf, twn, mtwn, legs, depths = _make()
    mtwn.fill_qty = 5  # 5/8 = 62.5% < 80%
    fills, incident = SpreadBroker3().place_entry(legs, depths)
    assert incident is not None and incident.reason == "legging_or_low_fill"
    # MTWN 成交 5 口 → 回沖（反向 BUY 5 口）
    assert any(o[0] == "MTWN.2612" and o[1] is Side.BUY and o[2] == 5 for o in mtwn.orders)


def test_partial_above_threshold_completes():
    txf, twn, mtwn, legs, depths = _make()
    mtwn.fill_qty = 7  # 7/8 = 87.5% >= 80%
    fills, incident = SpreadBroker3().place_entry(legs, depths)
    assert incident is None
    # 補齊剩餘 1 口
    assert any(o[2] == 1 for o in mtwn.orders)


def test_second_leg_fails_unwinds_first():
    txf, twn, mtwn, legs, depths = _make()
    twn.error = ValueError("boom")  # 非 OrderRejected → unknown → 回沖
    fills, incident = SpreadBroker3().place_entry(legs, depths)
    assert incident is not None
    # MTWN（先送）被回沖（反向 BUY）
    assert any(o[0] == "MTWN.2612" and o[1] is Side.BUY for o in mtwn.orders)
