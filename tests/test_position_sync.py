"""position_sync 測試：本地 position.json vs 交易所未平倉的比對。"""
from tw_futures.monitor.position_sync import reconcile_position


def test_local_held_but_exchange_flat_means_manual_close():
    assert reconcile_position("short", 0) == "flat_on_exchange"


def test_both_flat_in_sync():
    assert reconcile_position("flat", 0) == "in_sync"


def test_both_held_in_sync():
    assert reconcile_position("short", -1) == "in_sync"


def test_local_flat_but_exchange_held_is_mismatch():
    assert reconcile_position("flat", -1) == "mismatch"
