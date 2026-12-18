from datetime import datetime, timedelta
import json
from math import log
from types import SimpleNamespace

import pytest

from tw_futures.monitor.executable import BASELINE_METHOD, Book, Contract, active_months, evaluate, sgx_inputs
from tw_futures.monitor.shioaji_quote import monthly_txf


NOW = datetime.fromisoformat("2026-12-18T21:30:00+08:00")
FX = 33.12


def data():
    contracts = [Contract(root, code, month, datetime.fromisoformat(expiry)) for root, code, month, expiry in [
        ("TXF", "TXFA7", "202701", "2027-01-20T13:30:00+08:00"),
        ("TXF", "TXFB7", "202702", "2027-02-17T13:30:00+08:00"),
        ("MTWN", "MTWN.2612", "202612", "2026-12-30T13:50:00+08:00"),
        ("MTWN", "MTWN.2701", "202701", "2027-01-28T13:50:00+08:00"),
        ("MTWN", "MTWN.2702", "202702", "2027-02-25T13:50:00+08:00"),
    ]]
    books = {c.code: Book(NOW, 39000, 39001, 2, 2) if c.root == "TXF" else Book(NOW, 3300, 3300.25, 30, 30)
             for c in contracts}
    mid = log(39000.5) - log(3300.125) - .25 * log(FX)
    base = dict(asof="2026-12-17", method=BASELINE_METHOD, sample_count=10, mean=mid, std=.0003)
    return contracts, books, {"TXFA7/MTWN.2701": base, "TXFA7/MTWN.2612": dict(base)}


def run(inputs, pos=None, now=NOW):
    return evaluate(*inputs, pos or {"state": "flat"}, FX, now,
                    entry_z=2, exit_reversion=1.5, stop_pct=.03)


def test_same_month_preferred_then_liquidity_can_select_cross_month():
    contracts, books, stats = data()
    assert run((contracts, books, stats))[0]["pair"] == ["TXFA7", "MTWN.2701"]
    books["MTWN.2701"] = Book(NOW, 3300, 3300.25, 1, 30)
    assert run((contracts, books, stats))[0]["pair"] == ["TXFA7", "MTWN.2612"]
    books["MTWN.2612"] = Book(NOW, 3300, 3300.25, 30, 1)
    assert run((contracts, books, stats))[0]["reason"] == "no_liquid_synchronized_pair"


def test_midpoint_crossing_is_not_action_and_executable_sell_has_correct_sides():
    contracts, books, stats = data()
    base = stats["TXFA7/MTWN.2701"]
    base["mean"] -= 2.05 * base["std"]
    check, decision = run((contracts, books, stats))
    assert decision is None and check["sides"]["sell"]["z"] < 2
    base["mean"] -= base["std"]
    check, (decision, fill) = run((contracts, books, stats))
    assert check["action"] == "sell" and decision.state == "short"
    assert (fill["txf"], fill["mtwn"]) == (39000, 3300.25)
    base["mean"] += 6 * base["std"]
    check, (decision, fill) = run((contracts, books, stats))
    assert check["action"] == "buy" and decision.state == "long"
    assert (fill["txf"], fill["mtwn"]) == (39001, 3300)


@pytest.mark.parametrize("seconds", [4, 11, -1])
def test_skew_and_stale_or_future_depth_block_new_signals(seconds):
    contracts, books, stats = data()
    for code in ("MTWN.2612", "MTWN.2701"):
        books[code] = Book(NOW - timedelta(seconds=seconds), 3300, 3300.25, 30, 30)
    check, decision = run((contracts, books, stats))
    assert check["status"] == "blocked" and decision is None


def test_exact_prior_baseline_only():
    contracts, books, stats = data()
    del stats["TXFA7/MTWN.2701"]
    assert run((contracts, books, stats))[0]["reason"] == "exact_pair_baseline_unavailable"
    stats["TXFA7/MTWN.2701"] = dict(stats["TXFA7/MTWN.2612"], asof="2026-12-18")
    assert run((contracts, books, stats))[1] is None


def test_held_exact_pair_and_entry_baseline_are_frozen_and_legacy_is_not_migrated():
    contracts, books, stats = data()
    stats["TXFA7/MTWN.2701"]["mean"] += .0015
    _, (_, fill) = run((contracts, books, stats))
    pos = {"state": "long", "entry": fill}
    legacy, result = run((contracts, books, stats), {"state": "long", "entry": {"z": -3}})
    assert result is None and legacy["reason"] == "legacy_position_requires_reconciliation"
    books["TXFA7"] = Book(NOW, 39050, 39051, 2, 2)
    check, (decision, close) = run((contracts, books, {}), pos)
    assert decision.state == "flat" and check["action"] == "sell"
    assert close["mtwn_code"] == fill["mtwn_code"] and close["baseline"] == fill["baseline"]
    del books["MTWN.2701"]
    assert run((contracts, books, stats), pos)[0]["reason"] == "held_contract_depth_unavailable"


def test_legacy_twn_bridge_cannot_masquerade_as_mtwn():
    with pytest.raises(ValueError):
        sgx_inputs({"sym": "TWN.2612", "bid": 3300}, NOW)
    row = {"month": "202612", "code": "TWN.2612", "expiry": "2026-12-30T13:50:00+08:00"}
    with pytest.raises(ValueError):
        sgx_inputs({"schema_version": 1, "source": "sgx_mdc_exchange_depth", "published_at": NOW.isoformat(), "contracts": [row]}, NOW)


def test_monitor_without_mtwn_depth_and_closed_heartbeat_fail_closed(tmp_path, monkeypatch):
    from scripts import monitor_spread as monitor

    _, books, _ = data()
    from tw_futures.monitor.quote_source import Quote
    quote = Quote(39000, 39001, "TXFA7", "TWN.2612", 3300, True, FX, NOW.isoformat(), txf_books=books)
    monkeypatch.setattr(monitor, "MTWN_DEPTH", tmp_path / "no-mtwn.json")
    check, decision = monitor.check_execution(quote, {"state": "flat"}, NOW)
    assert decision is None and check["reason"] == "mtwn_exchange_depth_unavailable"
    path = tmp_path / "spread_signal.json"
    path.write_text(json.dumps({"signal": "old long", "pre_alert": True, "z": 3.2}), encoding="utf-8")
    monkeypatch.setattr(monitor, "OUT_JSON", path)
    monitor.touch_heartbeat(NOW.isoformat(), "evaluation_failed")
    actual = json.loads(path.read_text(encoding="utf-8"))
    assert actual["signal"] is None and not actual["pre_alert"] and actual["z"] == 3.2
    assert actual["execution_check"]["reason"] == "evaluation_failed"


def test_monthly_txf_ignores_alias_and_expiry_cutoff_rolls_into_next_month():
    candidates = monthly_txf([SimpleNamespace(code=code, delivery_month="202612", delivery_date="2026/12/16")
                              for code in ("TXFL6", "TXFR1", "TX1L6")])
    assert list(candidates) == ["TXFL6"]
    assert candidates["TXFL6"][0].expiry.isoformat() == "2026-12-16T13:30:00+08:00"
    contracts, books, stats = data()
    now = candidates["TXFL6"][0].expiry
    assert [c.code for c in active_months([candidates["TXFL6"][0], *contracts], "TXF", now)] == ["TXFA7", "TXFB7"]
    # Inside the entry cutoff a still-listed near month is excluded, not replaced by a third candidate.
    now = contracts[2].expiry - timedelta(hours=23)
    books = {k: Book(now, b.bid, b.ask, b.bid_size, b.ask_size) for k, b in books.items()}
    books["MTWN.2701"] = Book(now, 3300, 3300.25, 0, 0)
    assert run((contracts, books, stats), now=now)[0]["reason"] == "no_liquid_synchronized_pair"
