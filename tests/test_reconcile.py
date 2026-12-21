"""啟動對帳（三方核對）測試。"""
from tw_futures.execution.ledger import OrderLedger
from tw_futures.execution.reconcile import reconcile


def make_ledger(tmp_path):
    return OrderLedger(tmp_path / "ledger.sqlite")


def test_clean_startup_runs(tmp_path):
    led = make_ledger(tmp_path)
    r = reconcile(led, broker_orders=[], broker_fills=[], broker_positions={})
    assert r["mode"] == "RUNNING" and r["actions"] == []


def test_pending_submit_not_on_broker_aborts(tmp_path):
    led = make_ledger(tmp_path)
    cid = led.record_intent(group_id="G1", exchange="TAIFEX", symbol="TXFA7", side="BUY", qty=1)
    r = reconcile(led, broker_orders=[], broker_fills=[], broker_positions={})
    assert r["mode"] == "RUNNING"
    assert any(a["action"] == "abort" and a["client_order_id"] == cid for a in r["actions"])


def test_unknown_not_on_broker_aborts(tmp_path):
    led = make_ledger(tmp_path)
    cid = led.record_intent(group_id="G1", exchange="SGX", symbol="TWN.2701", side="SELL", qty=1)
    led.mark_unknown(cid)
    r = reconcile(led, broker_orders=[], broker_fills=[], broker_positions={})
    assert r["mode"] == "RUNNING"
    assert any(a["action"] == "abort" for a in r["actions"])


def test_broker_fill_backfills_then_position_matches(tmp_path):
    led = make_ledger(tmp_path)
    cid = led.record_intent(group_id="G1", exchange="TAIFEX", symbol="TXFA7", side="BUY", qty=1)
    led.mark_submitted(cid, "BROKER-1")
    r = reconcile(
        led,
        broker_orders=[{"broker_order_id": "BROKER-1", "symbol": "TXFA7", "side": "BUY", "qty": 1}],
        broker_fills=[{"broker_order_id": "BROKER-1", "exec_id": "E1", "symbol": "TXFA7",
                       "side": "BUY", "fill_qty": 1, "fill_price": 39000.0,
                       "fill_time": "2026-12-21T15:00:00+08:00"}],
        broker_positions={"TXFA7": 1},
    )
    assert r["mode"] == "RUNNING"
    assert any(a["action"] == "backfill_fill" for a in r["actions"])
    assert led.position("TXFA7") == 1


def test_position_mismatch_halts(tmp_path):
    led = make_ledger(tmp_path)
    led.record_intent(group_id="G1", exchange="TAIFEX", symbol="TXFA7", side="BUY", qty=1)
    r = reconcile(led, broker_orders=[], broker_fills=[], broker_positions={"TXFA7": 1})
    # DB 部位 0（無成交）vs 券商部位 1 → 不一致 → HALTED
    assert r["mode"] == "HALTED"
    assert any(a["action"] == "halt" for a in r["actions"])


def test_unknown_with_broker_match_stays_reconciling(tmp_path):
    led = make_ledger(tmp_path)
    cid = led.record_intent(group_id="G1", exchange="TAIFEX", symbol="TXFA7", side="BUY", qty=1)
    led.mark_submitted(cid, "BROKER-1")
    led.mark_unknown(cid)  # timeout 後標 UNKNOWN，券商端「有」這單但狀態不明
    r = reconcile(
        led,
        broker_orders=[{"broker_order_id": "BROKER-1", "symbol": "TXFA7", "side": "BUY", "qty": 1}],
        broker_fills=[], broker_positions={},
    )
    # 仍有 UNKNOWN → RECONCILING，不放行
    assert r["mode"] == "RECONCILING"
