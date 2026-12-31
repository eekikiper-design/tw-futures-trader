"""3 腿混合價差下單（TXF + TWN + MTWN）：難腿先送＋比例門檻補齊＋失敗回沖。

設計見 docs/architecture/SPREAD_3LEG_ORDER_DESIGN_2026-12-22.md。
離線執行層，不持有持久化 journal；回沖用「實際成交口數」。
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from math import isfinite
from typing import List, Optional, Sequence, Tuple

from ..contracts import ContractSpec
from ..models import Fill, Side
from .base import BrokerError, OrderRejected
from .spread_broker import LegOrder, LegOutcome


@dataclass(frozen=True)
class LegDepth:
    """一腿的深度快照（供難腿判斷）。"""

    best_bid: float
    best_ask: float
    bid_size: int
    ask_size: int

    def fillable(self, side: Side) -> int:
        return self.ask_size if side is Side.BUY else self.bid_size

    def depth_ratio(self, leg: LegOrder) -> float:
        """目標口數 / 可成交口數；>1 表示吃不完，越大越難。"""
        f = self.fillable(leg.side)
        return leg.qty / f if f else float("inf")


@dataclass(frozen=True)
class Spread3Incident:
    """3 腿送單事件（含每腿結果與回沖）。"""

    operation: str
    reason: str
    outcomes: Tuple[LegOutcome, ...]

    @property
    def settled_qty(self) -> int:
        """已確認成交的總口數（正負依方向）。"""
        return sum(o.confirmed_change for o in self.outcomes)


class Spread3ExecutionError(BrokerError):
    """3 腿未如預期完成；inspect incident 再決定。"""

    def __init__(self, incident: Spread3Incident) -> None:
        self.incident = incident
        legs = ", ".join(f"{o.order.spec.underlying}={o.status}({o.confirmed_qty})"
                         for o in incident.outcomes)
        super().__init__(f"spread3 {incident.operation} incomplete ({incident.reason!r}): {legs}")


class SpreadBroker3:
    """3 腿順序送單：難腿先、成交 ≥ 門檻補齊、< 門檻回沖、失敗回沖。"""

    def __init__(self, fill_threshold: float = 0.8):
        if not 0 < fill_threshold <= 1:
            raise ValueError("fill_threshold 必須介於 (0, 1]")
        self.fill_threshold = fill_threshold

    # ---- 排序 ----
    @staticmethod
    def _order_by_depth(
        legs: Sequence[LegOrder],
        depths: Sequence[LegDepth],
        refs: Sequence[float],
    ) -> List[Tuple[LegOrder, LegDepth, float]]:
        return sorted(zip(legs, depths, refs), key=lambda x: x[1].depth_ratio(x[0]), reverse=True)

    # ---- 送單 ----
    @staticmethod
    def _submit(leg: LegOrder, ref_price: float, reason: str,
                reduce_only: bool = False) -> LegOutcome:
        try:
            fill = leg.broker.place_market_order(
                leg.spec, leg.side, leg.qty, ref_price, reason=reason, reduce_only=reduce_only)
        except OrderRejected as exc:
            return LegOutcome(leg, "rejected", True, error=exc)
        except Exception as exc:
            return LegOutcome(leg, "unknown", False, error=exc)
        if not (isinstance(fill, Fill) and fill.symbol == leg.spec.underlying
                and fill.side is leg.side and type(fill.qty) is int and 0 < fill.qty <= leg.qty):
            return LegOutcome(leg, "unknown", False,
                              fill=fill if isinstance(fill, Fill) else None,
                              error=ValueError("fill 與送單不符"))
        if fill.qty == leg.qty:
            return LegOutcome(leg, "filled", True, fill.qty, fill)
        return LegOutcome(leg, "partial", False, fill.qty, fill)

    # ---- 回沖 ----
    def _unwind(self, outcomes: List[LegOutcome], reason: str) -> List[LegOutcome]:
        """反向平掉已成交腿（實際成交口數）；回沖失敗仍記錄。"""
        unwinds: List[LegOutcome] = []
        for o in outcomes:
            if o.status in ("filled", "partial") and o.confirmed_qty > 0:
                rev = dataclasses.replace(o.order, side=o.order.side.opposite(), qty=o.confirmed_qty)
                unwinds.append(self._submit(rev, 0.0, f"{reason}:unwind", reduce_only=True))
        return unwinds

    # ---- 主流程 ----
    def place_entry(
        self,
        legs: Sequence[LegOrder],
        depths: Sequence[LegDepth],
        reason: str = "",
        ref_prices: Optional[Sequence[float]] = None,
    ) -> Tuple[List[Fill], Optional[Spread3Incident]]:
        """依難腿順序送 3 腿。回傳 (已成交 fills, 未完成事件或 None)。"""
        if len(legs) != 3 or len(depths) != 3:
            raise ValueError("需要 3 腿＋3 深度")
        refs = list(ref_prices) if ref_prices else [0.0] * len(legs)
        self._preflight(legs, refs)
        ordered = self._order_by_depth(legs, depths, refs)

        outcomes: List[LegOutcome] = []
        for leg, _, ref in ordered:
            outcome = self._submit(leg, ref, reason)
            outcomes.append(outcome)
            if outcome.status == "filled":
                continue
            if outcome.status == "partial" and outcome.confirmed_qty / leg.qty >= self.fill_threshold:
                # 補齊剩餘（市價，接受滑價）
                remaining = leg.qty - outcome.confirmed_qty
                topup = self._submit(dataclasses.replace(leg, qty=remaining), ref, f"{reason}:topup")
                if topup.status == "filled":
                    outcomes.append(topup)
                    continue
            # 失敗／未達門檻 → 回沖已成交腿
            self._unwind(outcomes, reason)
            return [], Spread3Incident("entry", "legging_or_low_fill", tuple(outcomes))

        fills = [o.fill for o in outcomes if o.fill is not None]
        if len(fills) < 3:
            self._unwind(outcomes, reason)
            return [], Spread3Incident("entry", "incomplete_fills", tuple(outcomes))
        return fills, None

    @staticmethod
    def _preflight(legs: Sequence[LegOrder], refs: Sequence[float]) -> None:
        for leg, ref in zip(legs, refs):
            if type(leg.qty) is not int or leg.qty <= 0:
                raise ValueError("每腿需要正整數口數")
            if not isinstance(leg.side, Side):
                raise ValueError("每腿需要 Side")
            if (not isinstance(leg.spec, ContractSpec) or not isinstance(leg.spec.underlying, str)
                    or not leg.spec.underlying.strip()):
                raise ValueError("每腿需要契約 spec（underlying 非空）")
            if not callable(getattr(leg.broker, "place_market_order", None)):
                raise ValueError("每腿需要 broker")
            if not isinstance(ref, (float, int)) or not isfinite(ref) or ref < 0:
                raise ValueError("ref price 需非負有限值")
