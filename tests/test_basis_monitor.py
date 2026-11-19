import sys
sys.path.insert(0, "scripts")
from basis_monitor import build_watchlist


def test_watchlist_filters_near_settlement():
    wl = build_watchlist(window_days=40, top_n=20, asof="2026-11-10")
    assert len(wl) > 0
    assert (wl["T"] >= 1).all() and (wl["T"] <= 40).all()


def test_watchlist_has_contract_and_expiry():
    wl = build_watchlist(asof="2026-11-10", top_n=10)
    assert {"symbol", "contract", "expiry", "front_close", "T"} <= set(wl.columns)
