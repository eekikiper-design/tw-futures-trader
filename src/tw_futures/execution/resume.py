"""Crash recovery resume guard（fail-closed）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import List


class ResumeAction(str, Enum):
    RESUME = "resume"
    HALT = "halt"
    ABORT = "abort"


@dataclass
class ResumeContext:
    data_fresh: bool
    kill_switch_active: bool
    account_risk_ok: bool
    unknown_orders: int = 0
    in_session: bool = True
    policy: str = "auto_resume"
    reasons: List[str] = field(default_factory=list)


def decide_resume(ctx: ResumeContext) -> ResumeAction:
    if ctx.policy == "manual":
        return ResumeAction.ABORT
    checks = [
        (ctx.data_fresh, "data_stale"),
        (not ctx.kill_switch_active, "kill_switch_active"),
        (ctx.account_risk_ok, "account_risk_not_ok"),
        (ctx.unknown_orders == 0, "unknown_orders_present"),
        (ctx.in_session, "not_in_session"),
    ]
    failed = [reason for ok, reason in checks if not ok]
    if failed:
        return ResumeAction.HALT
    return ResumeAction.RESUME
