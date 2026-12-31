"""Sequential spread execution for offline use; not an atomic broker order.

Incidents describe only this call's observed fills. There is no durable journal,
late-fill reconciliation, or exchange-enforced reduce-only support here.
"""

from __future__ import annotations

import dataclasses
from math import isfinite
from typing import Literal, Optional, Tuple

from ..contracts import ContractSpec
from ..logger import get_logger
from ..models import Fill, Side
from .base import Broker, BrokerError, OrderRejected

log = get_logger("broker.spread")


@dataclasses.dataclass(frozen=True)
class LegOrder:
    """一腿的下單指令：走哪個券商 + 契約 + 口數 + 方向。"""

    broker: Broker
    spec: ContractSpec
    qty: int
    side: Side


@dataclasses.dataclass(frozen=True)
class LegOutcome:
    """Observed result: `fill` is the raw report, `confirmed_qty` is validated.

    `rejected` names the broker exception, not proof of zero fill unless settled.
    """

    order: LegOrder
    status: Literal["not_sent", "filled", "partial", "rejected", "unknown"]
    settled: bool
    confirmed_qty: int = 0
    fill: Optional[Fill] = None
    error: Optional[Exception] = None

    @property
    def confirmed_change(self) -> int:
        return self.order.side.sign * self.confirmed_qty


@dataclasses.dataclass(frozen=True)
class SpreadIncident:
    operation: Literal["entry", "close"]
    reason: str
    first: LegOutcome
    second: LegOutcome
    compensation: Optional[LegOutcome] = None

    @property
    def known_remaining_qty(self) -> Tuple[int, int]:
        """Signed target-leg quantities after applying confirmed fills only.

        For a close this starts from the caller's target, not broker positions.
        These figures are not necessarily the current quantities (see remaining_qty).
        """
        first, second = self.first.confirmed_change, self.second.confirmed_change
        if self.compensation is not None:
            first += self.compensation.confirmed_change
        if self.operation == "close":
            first -= self.first.order.side.sign * self.first.order.qty
            second -= self.second.order.side.sign * self.second.order.qty
        return first, second

    @property
    def remaining_qty(self) -> Tuple[Optional[int], Optional[int]]:
        """Exact quantities within this call's target, or None if unresolved."""
        first, second = self.known_remaining_qty
        first_settled = self.first.settled and (self.compensation is None or self.compensation.settled)
        return first if first_settled else None, second if self.second.settled else None


class SpreadExecutionError(BrokerError):
    """The pair did not finish as requested; inspect the incident before retrying."""

    def __init__(self, incident: SpreadIncident) -> None:
        self.incident = incident
        comp = incident.compensation
        super().__init__(
            f"spread {incident.operation} incomplete ({incident.reason!r}): "
            f"leg1 {incident.first.order.spec.underlying}={incident.first.status}, "
            f"leg2 {incident.second.order.spec.underlying}={incident.second.status}, "
            f"compensation={comp.status if comp else 'not_sent'}; "
            f"signed remaining={incident.remaining_qty} (None=unknown), "
            f"confirmed-fills-only={incident.known_remaining_qty}"
        )


class SpreadBroker:
    """Attempt both legs sequentially; report anything short of a full pair.

    Only set terminal_order_outcomes for offline backends that guarantee an
    OrderRejected means final zero fill and a partial Fill is final. Broker's
    general interface does not guarantee this, notably around cancellation.
    """

    def __init__(self, *, terminal_order_outcomes: bool = False) -> None:
        self._terminal_order_outcomes = terminal_order_outcomes

    def place_pair(
        self,
        first: LegOrder,
        second: LegOrder,
        reason: str = "",
        ref_price_first: float = 0.0,
        ref_price_second: float = 0.0,
    ) -> Tuple[Fill, Fill]:
        """Submit an entry; only a settled, unmatched first fill can be unwound."""
        self._preflight(first, second, ref_price_first, ref_price_second)
        return self._execute_pair("entry", first, second, reason, ref_price_first, ref_price_second)

    def close_pair(
        self,
        first: LegOrder,
        second: LegOrder,
        reason: str = "",
        *,
        ref_price_first: float = 0.0,
        ref_price_second: float = 0.0,
    ) -> Tuple[Fill, Fill]:
        """Close caller-verified holdings (original sides); never reopen on failure."""
        self._preflight(first, second, ref_price_first, ref_price_second)
        return self._execute_pair(
            "close", self._reverse(first, first.qty), self._reverse(second, second.qty),
            f"{reason}:close", ref_price_first, ref_price_second, reduce_only=True,
        )

    @staticmethod
    def _preflight(first: LegOrder, second: LegOrder, ref1: float, ref2: float) -> None:
        # Local validation only; there is no common broker-side preflight API.
        for leg, ref in ((first, ref1), (second, ref2)):
            if type(leg.qty) is not int or leg.qty <= 0:
                raise ValueError("each leg requires a positive integer qty")
            if not isinstance(leg.side, Side):
                raise ValueError("each leg requires a Side")
            if (not isinstance(leg.spec, ContractSpec) or not isinstance(leg.spec.underlying, str)
                    or not leg.spec.underlying.strip()):
                raise ValueError("each leg requires a contract with a symbol")
            if not callable(getattr(leg.broker, "place_market_order", None)):
                raise ValueError("each leg requires a broker")
            if not isinstance(ref, (float, int)) or not isfinite(ref) or ref < 0:
                raise ValueError("reference prices must be finite and non-negative")

    @staticmethod
    def _reverse(leg: LegOrder, qty: int) -> LegOrder:
        return dataclasses.replace(leg, side=leg.side.opposite(), qty=qty)

    def _submit(self, leg: LegOrder, ref_price: float, reason: str,
                reduce_only: bool = False) -> LegOutcome:
        try:
            fill = leg.broker.place_market_order(
                leg.spec, leg.side, leg.qty, ref_price, reason=reason,
                reduce_only=reduce_only,
            )
        except OrderRejected as exc:
            return LegOutcome(leg, "rejected", self._terminal_order_outcomes, error=exc)
        except Exception as exc:
            return LegOutcome(leg, "unknown", False, error=exc)

        if not (
            isinstance(fill, Fill) and fill.symbol == leg.spec.underlying and fill.side is leg.side
            and type(fill.qty) is int and 0 < fill.qty <= leg.qty
        ):
            return LegOutcome(
                leg, "unknown", False, fill=fill if isinstance(fill, Fill) else None,
                error=ValueError("fill does not match submitted symbol, side or quantity"),
            )
        if fill.qty == leg.qty:
            return LegOutcome(leg, "filled", True, fill.qty, fill)
        return LegOutcome(leg, "partial", self._terminal_order_outcomes, fill.qty, fill)

    def _execute_pair(
        self,
        operation: Literal["entry", "close"],
        first: LegOrder,
        second: LegOrder,
        reason: str,
        ref1: float,
        ref2: float,
        reduce_only: bool = False,
    ) -> Tuple[Fill, Fill]:
        leg1 = self._submit(first, ref1, f"{reason}:leg1", reduce_only=reduce_only)
        leg2 = LegOutcome(second, "not_sent", True)
        if leg1.status == "filled":
            leg2 = self._submit(second, ref2, f"{reason}:leg2", reduce_only=reduce_only)
            if leg2.status == "filled":
                assert leg1.fill is not None and leg2.fill is not None
                log.info("spread %s complete (%r): %s %+d, %s %+d", operation, reason,
                         first.spec.underlying, leg1.confirmed_change,
                         second.spec.underlying, leg2.confirmed_change)
                return leg1.fill, leg2.fill

        compensation = None
        if (operation == "entry" and leg1.settled and leg1.confirmed_qty > 0
                and leg2.settled and leg2.confirmed_qty == 0):
            # Stop after one attempt. In particular, don't alter an incomplete
            # hedge once leg2 filled any quantity, or guess about an unknown leg.
            compensation = self._submit(
                self._reverse(first, leg1.confirmed_qty), ref1, "legging-close",
                reduce_only=True,
            )

        incident = SpreadIncident(operation, reason, leg1, leg2, compensation)
        error = SpreadExecutionError(incident)
        if incident.remaining_qty == (0, 0):
            log.warning("%s", error)
        else:
            log.critical("%s; reconcile before retrying", error)
        cause = next(
            (outcome.error for outcome in (leg1, leg2, compensation)
             if outcome is not None and outcome.error is not None),
            None,
        )
        raise error from cause
