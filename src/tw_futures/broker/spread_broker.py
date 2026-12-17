"""兩腿價差下單（SpreadBroker）＋ legging 防護。

對應 CODE_MAP §8.5 / TODO C8。在單腿 `ShioajiBroker.place_market_order` 之上，
把「兩腿先後下單」包成一筆，若第二腿未成交就立即平掉第一腿，避免單邊曝險。

用法（示意）：
    broker = ShioajiBroker(session, config)
    sb = SpreadBroker(broker)
    # 開空價差 = 賣 TXF + 買 MTWN
    sb.place_pair(
        LegOrder(spec_txf, qty=1, side=Side.SELL),   # 先下流動性較差的腿？由呼叫端決定順序
        LegOrder(spec_mtwn, qty=18, side=Side.BUY),
        reason="entry_short",
    )
"""

from __future__ import annotations

import dataclasses
import time
from typing import Optional

from ..contracts import ContractSpec
from ..logger import get_logger
from ..models import Fill, Side
from .base import OrderRejected
from .shioaji import ShioajiBroker

log = get_logger("broker.spread")


@dataclasses.dataclass
class LegOrder:
    """一腿的下單指令。"""

    spec: ContractSpec
    qty: int
    side: Side


class SpreadBroker:
    """兩腿價差下單 + legging 防護。"""

    def __init__(self, broker: ShioajiBroker, legging_close_timeout_sec: float = 10.0):
        self.broker = broker
        self.legging_close_timeout_sec = legging_close_timeout_sec

    def place_pair(
        self,
        first: LegOrder,
        second: LegOrder,
        reason: str = "",
        ref_price_first: float = 0.0,
        ref_price_second: float = 0.0,
    ) -> tuple[Fill, Fill]:
        """先下 first 腿、成交後下 second 腿；second 未成 → 立即平掉 first（legging 防護）。

        呼叫端負責決定「哪一腿先下」——慣例是「流動性較差／較難成交」的那腿先下，
        確保它先鎖定，再下流動性好的那腿。
        """
        if first.qty <= 0 or second.qty <= 0:
            raise ValueError("兩腿口數都必須 > 0")

        fill1 = self.broker.place_market_order(
            first.spec, first.side, first.qty, ref_price_first,
            reason=f"{reason}:leg1",
        )
        log.info(
            "價差腿1成交 %s %s %d 口 @ %.2f",
            first.spec.underlying, first.side.value, fill1.qty, fill1.price,
        )

        try:
            fill2 = self.broker.place_market_order(
                second.spec, second.side, second.qty, ref_price_second,
                reason=f"{reason}:leg2",
            )
        except OrderRejected as exc:
            log.error(
                "legging 防護：第二腿 %s 未成交（%s），立即反向平掉第一腿 %s",
                second.spec.underlying, exc, first.spec.underlying,
            )
            self._close_leg(first)
            raise OrderRejected(
                f"兩腿價差下單失敗：第二腿未成交，已平掉第一腿（{exc}）"
            ) from exc

        log.info(
            "價差腿2成交 %s %s %d 口 @ %.2f",
            second.spec.underlying, second.side.value, fill2.qty, fill2.price,
        )
        return fill1, fill2

    def close_pair(
        self,
        first: LegOrder,
        second: LegOrder,
        reason: str = "",
    ) -> tuple[Fill, Fill]:
        """反向平倉（腿方向取 opposite）。"""
        return self.place_pair(
            LegOrder(first.spec, first.qty, first.side.opposite()),
            LegOrder(second.spec, second.qty, second.side.opposite()),
            reason=f"{reason}:close",
        )

    def _close_leg(self, leg: LegOrder) -> Optional[Fill]:
        """legging 防護：反向平掉已成交的那一腿（IOC、可成交價）。"""
        try:
            fill = self.broker.place_market_order(
                leg.spec, leg.side.opposite(), leg.qty, 0.0,
                reason="legging-close",
            )
            log.warning(
                "legging 防護已平掉 %s %d 口 @ %.2f",
                leg.spec.underlying, fill.qty, fill.price,
            )
            return fill
        except Exception as exc:  # pragma: no cover - 需真實環境
            log.critical(
                "legging 防護平倉也失敗，需人工介入：%s %s（%s）",
                leg.spec.underlying, leg.qty, exc,
            )
            return None
