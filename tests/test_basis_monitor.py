import sys
from pathlib import Path

import pytest

sys.path.insert(0, "scripts")

# 個股期貨 basis 屬「已封存」策略軌，其資料 data/taifex/ 不在價差遷移包內。
# 缺檔時整檔 skip，讓「乾淨 clone」也能 pytest 全綠。
pytestmark = pytest.mark.skipif(
    not (Path(__file__).resolve().parents[1] / "data/taifex/front/front_month.csv").exists(),
    reason="缺 data/taifex/front/front_month.csv（個股期貨 basis 資料，非價差主線）",
)

from basis_monitor import build_watchlist  # noqa: E402


def test_watchlist_filters_near_settlement():
    wl = build_watchlist(window_days=40, top_n=20, asof="2026-11-10")
    assert len(wl) > 0
    assert (wl["T"] >= 1).all() and (wl["T"] <= 40).all()


def test_watchlist_has_contract_and_expiry():
    wl = build_watchlist(asof="2026-11-10", top_n=10)
    assert {"symbol", "contract", "expiry", "front_close", "T"} <= set(wl.columns)
