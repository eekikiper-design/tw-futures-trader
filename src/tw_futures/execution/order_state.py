"""Order state machine（Phase 5+）。"""

from __future__ import annotations

from enum import Enum


class OrderState(str, Enum):
    PENDING = "pending"
    SUBMITTED = "submitted"
    FILLED = "filled"
    PARTIALLY_FILLED = "partially_filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    TIMEOUT = "timeout"
    UNKNOWN = "unknown"


TERMINAL_STATES = {OrderState.FILLED, OrderState.PARTIALLY_FILLED, OrderState.CANCELLED, OrderState.REJECTED}


def classify_status(text: str) -> OrderState:
    t = (text or "").strip().lower()
    mapping = {
        "pending": OrderState.PENDING,
        "submitted": OrderState.SUBMITTED,
        "pendingsubmit": OrderState.SUBMITTED,
        "filled": OrderState.FILLED,
        "partfilled": OrderState.PARTIALLY_FILLED,
        "partiallyfilled": OrderState.PARTIALLY_FILLED,
        "cancelled": OrderState.CANCELLED,
        "canceled": OrderState.CANCELLED,
        "failed": OrderState.REJECTED,
        "rejected": OrderState.REJECTED,
        "timeout": OrderState.TIMEOUT,
    }
    return mapping.get(t, OrderState.UNKNOWN)
