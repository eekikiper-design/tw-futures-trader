"""價差下單執行器：把 evaluate 輸出 + 3 腿 broker 接成 SpreadBroker3 下單。

純下單層，不含訊號/保證金/口數 gate（那些在 monitor_spread.py 的執行器循環裡）。
供 E2「live 下單」分支使用；paper 分支維持 monitor_spread 的 append_trade 不動。
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from ..broker.base import Broker
from ..broker.spread_broker3 import Spread3Incident, SpreadBroker3
from ..broker.spread_orders import build_spread3_legs
from ..models import Fill


class SpreadExecutor:
    """3 腿價差下單執行器（TXF + TWN + MTWN）。"""

    def __init__(self, txf_broker: Broker, twn_broker: Broker, mtwn_broker: Broker,
                 fill_threshold: float = 0.8) -> None:
        self.txf_broker = txf_broker
        self.twn_broker = twn_broker
        self.mtwn_broker = mtwn_broker
        self._spread3 = SpreadBroker3(fill_threshold=fill_threshold)

    def execute(self, prices: dict, books: Dict[str, object], action: str,
                reason: str = "") -> Tuple[List[Fill], Optional[Spread3Incident]]:
        """進場或平倉的 3 腿下單。action="buy"（做多價差）或 "sell"（做空價差）。"""
        legs, depths = build_spread3_legs(
            prices, books, action, self.txf_broker, self.twn_broker, self.mtwn_broker)
        return self._spread3.place_entry(legs, depths, reason)
