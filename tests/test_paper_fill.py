from scripts.paper_daily import compute_fill_event


def test_fill_event_flip():
    prev = {"asof": "2026-11-12", "side": "SELL", "contracts": 1, "fill_price": 100.0}
    rec = {"asof": "2026-11-13", "side": "BUY", "contracts": 1, "fill_price": 90.0}
    event = compute_fill_event(prev, rec, 10)
    assert event["closed_qty"] == 1
    # short flip: entry 100 (short), exit 90 -> profit = (100-90)*10 = 100
    assert event["realized_pnl_twd"] == 100.0


def test_fill_event_no_change():
    prev = {"asof": "2026-11-12", "side": "SELL", "contracts": 1, "fill_price": 100.0}
    rec = {"asof": "2026-11-13", "side": "SELL", "contracts": 1, "fill_price": 90.0}
    assert compute_fill_event(prev, rec, 10) is None
