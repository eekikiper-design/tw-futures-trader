"""啟動對帳：三方核對（DB 委託 vs 券商成交 vs 實際部位），對平才放行。

依參考文件：啟動預設 RECONCILING（fail-closed），撈未結案委託 → 券商核對 →
只有「沒有任何 UNKNOWN 委託」且「本機部位 == 券商真實部位」才切 RUNNING。
"""

from __future__ import annotations

from typing import Any, Dict, List

from .ledger import PENDING_SUBMIT, UNKNOWN, OrderLedger


def reconcile(ledger: OrderLedger, *, broker_orders: List[Dict[str, Any]],
              broker_fills: List[Dict[str, Any]], broker_positions: Dict[str, int]) -> Dict[str, Any]:
    """三方核對並落盤。

    broker_orders    : 券商委託（含 broker_order_id）。
    broker_fills     : 券商成交（含 broker_order_id + exec_id）。
    broker_positions : 券商真實部位 {symbol: qty}。

    回傳 {"mode": RUNNING|RECONCILING|HALTED, "actions": [...]}。
    """
    actions: List[Dict[str, Any]] = []
    broker_order_ids = {o["broker_order_id"] for o in broker_orders if o.get("broker_order_id")}

    # 1. 未結案委託核對：PENDING_SUBMIT/UNKNOWN 若券商端查無此單 → ABORT（不可盲目補送）
    for o in ledger.open_orders():
        bid = o.get("broker_order_id")
        if o["status"] in (PENDING_SUBMIT, UNKNOWN) and (not bid or bid not in broker_order_ids):
            ledger.mark_aborted(o["client_order_id"])
            actions.append({"action": "abort", "client_order_id": o["client_order_id"],
                            "reason": "broker_not_found"})

    # 2. 券商端成交，本機沒有 → 補寫（source=RECONCILE，靠 UNIQUE 去重）
    for f in broker_fills:
        order = ledger.find_by_broker_order_id(f["broker_order_id"]) if f.get("broker_order_id") else None
        cid = order["client_order_id"] if order else f.get("client_order_id", "")
        new = ledger.record_fill(
            client_order_id=cid, broker_order_id=f["broker_order_id"], exec_id=f["exec_id"],
            symbol=f["symbol"], side=f["side"], fill_qty=f["fill_qty"], fill_price=f["fill_price"],
            fill_time=f["fill_time"], source="RECONCILE",
        )
        if new:
            actions.append({"action": "backfill_fill", "broker_order_id": f["broker_order_id"],
                            "exec_id": f["exec_id"]})

    # 3. DB 推算部位 vs 券商真實部位 → 不一致（含單腿殘留）→ HALT
    halted = False
    for symbol, broker_qty in broker_positions.items():
        db_qty = ledger.position(symbol)
        if db_qty != broker_qty:
            halted = True
            actions.append({"action": "halt", "symbol": symbol, "db_qty": db_qty,
                            "broker_qty": broker_qty})

    # 4. 放行條件：無 UNKNOWN 且部位一致 → RUNNING；否則 HALTED/RECONCILING
    if halted:
        ledger.set_mode("HALTED")
        return {"mode": "HALTED", "actions": actions}
    remaining_unknown = any(o["status"] == UNKNOWN for o in ledger.open_orders())
    if remaining_unknown:
        ledger.set_mode("RECONCILING")
        return {"mode": "RECONCILING", "actions": actions}
    ledger.set_mode("RUNNING")
    return {"mode": "RUNNING", "actions": actions}
