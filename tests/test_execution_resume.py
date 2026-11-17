from tw_futures.execution.order_state import OrderState, classify_status, TERMINAL_STATES
from tw_futures.execution.resume import ResumeAction, ResumeContext, decide_resume


def test_classify_status():
    assert classify_status("Filled") == OrderState.FILLED
    assert classify_status("PartFilled") == OrderState.PARTIALLY_FILLED
    assert classify_status("PendingSubmit") == OrderState.SUBMITTED
    assert classify_status("weird") == OrderState.UNKNOWN
    assert OrderState.UNKNOWN not in TERMINAL_STATES


def test_resume_ok():
    assert decide_resume(ResumeContext(True, False, True)) == ResumeAction.RESUME


def test_resume_fail_closed_on_unknown():
    ctx = ResumeContext(True, False, True, unknown_orders=1)
    assert decide_resume(ctx) == ResumeAction.HALT


def test_manual_policy_aborts():
    ctx = ResumeContext(True, False, True, policy="manual")
    assert decide_resume(ctx) == ResumeAction.ABORT
