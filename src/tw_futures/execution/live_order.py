"""live 下單入口：gate → SpreadExecutor，供 monitor_spread.py 的 live 分支呼叫。

把 E5（gate）＋ E2（SpreadExecutor）接成一個可測的入口；paper 分支不受影響。
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from ..broker.base import Broker
from ..broker.spread_broker3 import Spread3Incident
from ..models import Fill
from .gate import execution_gate
from .spread_executor import SpreadExecutor


def submit_live_spread(
    prices: dict,
    books: Dict[str, object],
    action: str,
    txf_broker: Broker,
    twn_broker: Broker,
    mtwn_broker: Broker,
    *,
    kill_active: bool,
    margin_sufficient: bool,
    qty_available: bool,
    reduce_only: bool,
    reason: str = "",
) -> Tuple[Optional[List[Fill]], Optional[Spread3Incident], Optional[str]]:
    """live 3 腿下單入口。回傳 (fills, incident, gate_reason)。

    gate 不通過 → (None, None, gate_reason)；通過 → SpreadExecutor.execute 的結果，gate_reason=None。
    """
    ok, gate_reason = execution_gate(kill_active, margin_sufficient, qty_available, reduce_only)
    if not ok:
        return None, None, gate_reason
    executor = SpreadExecutor(txf_broker, twn_broker, mtwn_broker)
    fills, incident = executor.execute(prices, books, action, reason)
    return fills, incident, None
