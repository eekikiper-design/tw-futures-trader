"""價差 3 腿下單映射：`evaluate` 的輸出 → `SpreadBroker3` 的 LegOrder/LegDepth。

把「價差訊號的單邊價量」轉成「3 腿下單指令＋完整委託簿深度」，供 SpreadBroker3.place_entry。
純函式、無副作用，方便單獨測試。
"""
from __future__ import annotations

from typing import Dict, List, Sequence, Tuple

from ..contracts import ContractSpec
from ..models import Side
from .base import Broker
from .spread_broker import LegOrder
from .spread_broker3 import LegDepth

# 三腿契約乘數（config/spread.yaml）
MULTIPLIERS = {"TXF": 200.0, "TWN": 40.0, "MTWN": 4.0}
ROOTS = ("TXF", "TWN", "MTWN")


def build_spread3_legs(
    prices: dict,
    books: Dict[str, object],
    action: str,
    txf_broker: Broker,
    twn_broker: Broker,
    mtwn_broker: Broker,
) -> Tuple[List[LegOrder], List[LegDepth]]:
    """`evaluate` 的 prices＋books＋action → (3 腿 LegOrder, 3 腿 LegDepth)。

    action: "buy"＝做多價差（買 TXF、賣 TWN、賣 MTWN）；"sell"＝做空價差（賣 TXF、買 TWN、買 MTWN）。
    prices 需含 exec_qty（{txf,twn,mtwn}）與 txf_code/twn_code/mtwn_code。
    books 為 {契約代碼: Book(bid/ask/bid_size/ask_size)}。
    """
    if action == "buy":
        sides = {"TXF": Side.BUY, "TWN": Side.SELL, "MTWN": Side.SELL}
    elif action == "sell":
        sides = {"TXF": Side.SELL, "TWN": Side.BUY, "MTWN": Side.BUY}
    else:
        raise ValueError(f"未知 action：{action}")

    brokers = {"TXF": txf_broker, "TWN": twn_broker, "MTWN": mtwn_broker}
    code_key = {"TXF": "txf_code", "TWN": "twn_code", "MTWN": "mtwn_code"}
    exec_qty = prices.get("exec_qty") or {}

    legs: List[LegOrder] = []
    depths: List[LegDepth] = []
    for root in ROOTS:
        code = prices.get(code_key[root])
        qty = int(exec_qty.get(root.lower(), 0))
        spec = ContractSpec(underlying=code, product=root, multiplier=MULTIPLIERS[root])
        legs.append(LegOrder(brokers[root], spec, qty, sides[root]))
        book = books.get(code)
        if book is None:
            raise ValueError(f"缺委託簿：{code}")
        depths.append(LegDepth(best_bid=float(book.bid), best_ask=float(book.ask),
                               bid_size=int(book.bid_size), ask_size=int(book.ask_size)))
    return legs, depths
