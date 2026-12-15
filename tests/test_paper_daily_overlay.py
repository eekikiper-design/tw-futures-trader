"""paper_daily 出場覆蓋層整合測試（只驗結構，不寫檔）。"""

from pathlib import Path

import pytest

# TMF paper 屬「已封存」策略軌，其資料 data/taifex/ 不在價差遷移包內。
# 缺檔時整檔 skip，讓「乾淨 clone」也能 pytest 全綠。
pytestmark = pytest.mark.skipif(
    not (Path(__file__).resolve().parents[1] / "data/taifex/index/TMF_rolladj.csv").exists(),
    reason="缺 data/taifex/index/TMF_rolladj.csv（TMF paper 資料，非價差主線）",
)

from scripts.paper_daily import apply_exit_overlay, build_record  # noqa: E402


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
