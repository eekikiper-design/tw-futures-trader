"""平倉同步：比對本地 position.json 與交易所真實未平倉（QINVF）。

使用者可在手機 APP 平倉；系統每輪查 QINVF，若交易所已平但本地仍有倉，
就判定「已手動平倉」，回傳 flat_on_exchange 讓執行器更新本地並重啟監聽。
純比對邏輯，不連線；查 QINVF 由呼叫方注入 exchange_qty。
"""
from __future__ import annotations

from typing import Literal

SyncVerdict = Literal["in_sync", "flat_on_exchange", "mismatch"]


def reconcile_position(local_state: str, exchange_qty: int) -> SyncVerdict:
    """比對本地持倉狀態 vs 交易所淨未平倉口數。

    - local_state：position.json 的 state（"flat"|"long"|"short"）。
    - exchange_qty：交易所淨未平倉（有號數，正多負空；0=無部位）。

    回傳：
      "in_sync"          ：本地與交易所一致（無動作）。
      "flat_on_exchange" ：交易所已無部位、但本地有倉 → 手機平倉，需更新本地 flat。
      "mismatch"         ：本地 flat 但交易所有倉 → 異常，需人工對帳。
    """
    if local_state != "flat" and exchange_qty == 0:
        return "flat_on_exchange"
    if local_state == "flat" and exchange_qty != 0:
        return "mismatch"
    return "in_sync"
