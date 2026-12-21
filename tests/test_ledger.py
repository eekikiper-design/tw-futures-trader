"""OrderLedger（唯一真實狀態 SQLite）測試：落盤／去重／部位／重啟停送。"""
from tw_futures.execution.ledger import (
    PENDING_SUBMIT,
    UNKNOWN,
    OrderLedger,
)


def make_ledger(tmp_path):
    return OrderLedger(tmp_path / "ledger.sqlite")


def test_outbox_intent_submit_rejected_unknown(tmp_path):
    led = make_ledger(tmp_path)
    cid = led.record_intent(group_id="G1", exchange="TAIFEX", symbol="TXFA7", side="BUY", qty=1)
    assert cid
    assert led.open_orders()[0]["status"] == PENDING_SUBMIT

    led.mark_submitted(cid, "BROKER-1")
    assert led.open_orders()[0]["broker_order_id"] == "BROKER-1"

    cid2 = led.record_intent(group_id="G2", exchange="SGX", symbol="TWN.2701", side="SELL", qty=1)
    led.mark_unknown(cid2)  # timeout 標 UNKNOWN，不標 FAILED
    assert [o["status"] for o in led.open_orders() if o["client_order_id"] == cid2] == [UNKNOWN]


def test_fill_dedup_and_position_from_db(tmp_path):
    led = make_ledger(tmp_path)
    cid = led.record_intent(group_id="G1", exchange="TAIFEX", symbol="TXFA7", side="BUY", qty=2)
    led.mark_submitted(cid, "BROKER-1")

    assert led.record_fill(client_order_id=cid, broker_order_id="BROKER-1", exec_id="E1",
                           symbol="TXFA7", side="BUY", fill_qty=1, fill_price=39000.0,
                           fill_time="2026-12-21T15:00:00+08:00")
    # 重複 exec_id → 忽略，不重複累加
    assert not led.record_fill(client_order_id=cid, broker_order_id="BROKER-1", exec_id="E1",
                               symbol="TXFA7", side="BUY", fill_qty=1, fill_price=39000.0,
                               fill_time="2026-12-21T15:00:00+08:00")
    assert led.filled_qty("BROKER-1") == 1
    assert led.position("TXFA7") == 1  # BUY 1

    # 補第二口 → FILLED
    led.record_fill(client_order_id=cid, broker_order_id="BROKER-1", exec_id="E2",
                    symbol="TXFA7", side="BUY", fill_qty=1, fill_price=39001.0,
                    fill_time="2026-12-21T15:01:00+08:00")
    assert led.filled_qty("BROKER-1") == 2

    # SELL 抵銷 → 淨部位為 0
    cid2 = led.record_intent(group_id="G1", exchange="TAIFEX", symbol="TXFA7", side="SELL", qty=2)
    led.mark_submitted(cid2, "BROKER-2")
    led.record_fill(client_order_id=cid2, broker_order_id="BROKER-2", exec_id="E3",
                    symbol="TXFA7", side="SELL", fill_qty=2, fill_price=39002.0,
                    fill_time="2026-12-21T15:02:00+08:00")
    assert led.position("TXFA7") == 0


def test_open_orders_and_system_mode(tmp_path):
    led = make_ledger(tmp_path)
    # 預設 RECONCILING（fail-closed）
    assert led.get_mode() == "RECONCILING"
    led.set_mode("RUNNING")
    assert led.get_mode() == "RUNNING"

    led.record_intent(group_id="G1", exchange="TAIFEX", symbol="TXFA7", side="BUY", qty=1)
    assert len(led.open_orders()) == 1
