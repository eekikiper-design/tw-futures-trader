"""paper_daily 出場覆蓋層整合測試（只驗結構，不寫檔）。"""

from scripts.paper_daily import apply_exit_overlay, build_record


def test_overlay_disabled_is_passthrough():
    rec = build_record(None, "t")
    before = dict(rec)
    out = apply_exit_overlay(rec, None, enabled=False)
    assert out == before


def test_overlay_enabled_adds_fields_and_only_reduces_exposure():
    rec = build_record(None, "t")
    before = dict(rec)
    out = apply_exit_overlay(dict(rec), None, enabled=True)
    for key in ("mfe_points", "mae_points", "trail_armed", "exit_reason", "lock_until"):
        assert key in out
    assert abs(out["actual_weight"]) <= abs(before["actual_weight"]) + 1e-9
    assert out["contracts"] <= before["contracts"]
