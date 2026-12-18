"""Restart flow：把 order states 接回 resume guard。"""

from __future__ import annotations

from dataclasses import replace
from typing import Iterable, Tuple

from .order_state import TERMINAL_STATES, classify_status
from .resume import ResumeAction, ResumeContext, decide_resume


def ambiguous_count(order_states: Iterable[str]) -> int:
    """Outstanding orders also block restart, even when their last state is known."""
    return sum(1 for s in order_states if classify_status(s) not in TERMINAL_STATES)


def restart_decision(order_states: Iterable[str], ctx: ResumeContext) -> Tuple[ResumeAction, str]:
    """Evaluate a caller-supplied, reconciled inventory; not a broker query."""
    ambiguous = ambiguous_count(order_states)
    ctx2 = replace(ctx, unknown_orders=ctx.unknown_orders + ambiguous)
    if ctx2.unknown_orders > 0:
        return ResumeAction.HALT, f"ambiguous_orders={ctx2.unknown_orders}（先查證，不得 resume）"
    return decide_resume(ctx2), ""
