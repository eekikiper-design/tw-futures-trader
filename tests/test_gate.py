"""execution_gate 測試：KILL_SWITCH／保證金／口數 gate。"""
from tw_futures.execution.gate import execution_gate


def test_kill_blocks_open():
    ok, reason = execution_gate(True, True, True, reduce_only=False)
    assert not ok and "禁開新倉" in reason


def test_kill_allows_close():
    ok, _ = execution_gate(True, True, True, reduce_only=True)
    assert ok


def test_margin_insufficient_blocks():
    ok, reason = execution_gate(False, False, True, reduce_only=False)
    assert not ok and "保證金" in reason


def test_qty_unavailable_blocks():
    ok, reason = execution_gate(False, True, False, reduce_only=False)
    assert not ok and "口數" in reason


def test_all_clear_passes():
    ok, _ = execution_gate(False, True, True, reduce_only=False)
    assert ok
