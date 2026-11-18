import numpy as np

from tw_futures.research.entry_guard import EntryGuard, compute_limits


def test_depth_check():
    g = EntryGuard()
    ok, _ = g.check_depth(ask_size1=30, need_buy_lots=10, bid_size1=30, need_short_lots=10)
    assert ok
    ok2, why = g.check_depth(ask_size1=20, need_buy_lots=10, bid_size1=30, need_short_lots=10)
    assert not ok2 and "Ask" in why
    ok3, why3 = g.check_depth(None, 10, None, 10)
    assert not ok3 and "L1" in why3


def test_limit_check():
    g = EntryGuard()
    up, down = compute_limits(100.0)
    assert up == 110.0 and down == 90.0
    ok, _ = g.check_limit(100.0, up, down)
    assert ok
    bad, why = g.check_limit(109.0, up, down)  # 距漲停 1%，< 1.5%
    assert not bad and "1.5%" in why


def test_slippage():
    g = EntryGuard(slip_ticks=1, tick_size=0.5)
    assert g.apply_slippage(100.0, 1) == 100.5
    assert g.apply_slippage(100.0, -1) == 99.5


def test_validate_depth_blocks():
    g = EntryGuard()
    snap = {"ask_size1": None, "bid_size1": None, "need_buy_lots": 1, "need_short_lots": 1, "price": 100.0, "limit_up": 110.0, "limit_down": 90.0}
    ok, why = g.validate(snap)
    assert not ok and "L1" in why
