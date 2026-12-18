import pytest

from tw_futures.execution.restart import ambiguous_count, restart_decision
from tw_futures.execution.resume import ResumeAction, ResumeContext


def test_ambiguous_count():
    assert ambiguous_count(["Filled", "unknown", "Timeout", "Cancelled"]) == 2


def test_unknown_halts_restart():
    ctx = ResumeContext(data_fresh=True, kill_switch_active=False, account_risk_ok=True, in_session=True)
    action, reason = restart_decision(["Filled", "unknown"], ctx)
    assert action == ResumeAction.HALT
    assert "ambiguous_orders" in reason


@pytest.mark.parametrize("status", ["Pending", "PendingSubmit", "Submitted", "PartFilled", "Timeout"])
def test_nonterminal_order_halts_restart_even_when_account_is_healthy(status):
    ctx = ResumeContext(data_fresh=True, kill_switch_active=False, account_risk_ok=True)
    action, reason = restart_decision(["Filled", status, "Cancelled"], ctx)
    assert action == ResumeAction.HALT
    assert "ambiguous_orders=1" in reason


def test_clean_restart_resumes():
    ctx = ResumeContext(data_fresh=True, kill_switch_active=False, account_risk_ok=True, in_session=True)
    action, _ = restart_decision(["Filled", "Cancelled"], ctx)
    assert action == ResumeAction.RESUME
