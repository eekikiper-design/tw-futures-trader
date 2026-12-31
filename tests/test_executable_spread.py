from datetime import datetime, timedelta
import json
from math import log
from types import SimpleNamespace

import pytest

from tw_futures.monitor.executable import Book, Contract, active_months, evaluate, sgx_inputs
from tw_futures.monitor.shioaji_quote import monthly_txf


NOW = datetime.fromisoformat("2026-12-18T21:30:00+08:00")
FX = 33.12


def data():
    contracts = [Contract(root, code, month, datetime.fromisoformat(expiry)) for root, code, month, expiry in [
        ("TXF", "TXFA7", "202701", "2027-01-20T13:30:00+08:00"),
        ("TXF", "TXFB7", "202702", "2027-02-17T13:30:00+08:00"),
        ("TWN", "TWN.2612", "202612", "2026-12-30T13:50:00+08:00"),
        ("TWN", "TWN.2701", "202701", "2027-01-28T13:50:00+08:00"),
        ("TWN", "TWN.2702", "202702", "2027-02-25T13:50:00+08:00"),
        ("MTWN", "MTWN.2612", "202612", "2026-12-30T13:50:00+08:00"),
        ("MTWN", "MTWN.2701", "202701", "2027-01-28T13:50:00+08:00"),
        ("MTWN", "MTWN.2702", "202702", "2027-02-25T13:50:00+08:00"),
    ]]
    books = {c.code: Book(NOW, 39000, 39001, 2, 2) if c.root == "TXF" else Book(NOW, 3300, 3300.25, 30, 30)
             for c in contracts}
    mid = log(39000.5) - log(3300.125) - .25 * log(FX)
    stats = dict(asof="2026-12-17", mean=mid, std=.0003)
    return contracts, books, stats


def run(inputs, pos=None, now=NOW):
    return evaluate(*inputs, pos or {"state": "flat"}, FX, now,
                    entry_z=2, exit_reversion=1.5, stop_pct=.03)


def test_same_month_preferred_then_liquidity_can_select_cross_month():
    contracts, books, stats = data()
    assert run((contracts, books, stats))[0]["pair"] == ["TXFA7", "TWN.2701"]
    books["TWN.2701"] = Book(NOW, 3300, 3300.25, 0, 30)
    assert run((contracts, books, stats))[0]["pair"] == ["TXFA7", "TWN.2612"]
    books["TWN.2612"] = Book(NOW, 3300, 3300.25, 30, 0)
    assert run((contracts, books, stats))[0]["reason"] == "no_liquid_synchronized_pair"


def test_midpoint_crossing_is_not_action_and_executable_sell_has_correct_sides():
    contracts, books, stats = data()
    stats["mean"] -= 2.05 * stats["std"]
    check, decision = run((contracts, books, stats))
    assert decision is None and check["sides"]["sell"]["z"] < 2
    stats["mean"] -= stats["std"]
    check, (decision, fill) = run((contracts, books, stats))
    assert check["action"] == "sell" and decision.state == "short"
    assert (fill["txf"], fill["twn"]) == (39000, 3300.25)
    stats["mean"] += 6 * stats["std"]
    check, (decision, fill) = run((contracts, books, stats))
    assert check["action"] == "buy" and decision.state == "long"
    assert (fill["txf"], fill["twn"]) == (39001, 3300)


@pytest.mark.parametrize("seconds", [4, 11, -1])
def test_skew_and_stale_or_future_depth_block_new_signals(seconds):
    contracts, books, stats = data()
    for code in ("TWN.2612", "TWN.2701"):
        books[code] = Book(NOW - timedelta(seconds=seconds), 3300, 3300.25, 30, 30)
    check, decision = run((contracts, books, stats))
    assert check["status"] == "blocked" and decision is None


def test_baseline_required_and_not_stale():
    contracts, books, stats = data()
    assert run((contracts, books, None))[0]["reason"] == "exact_pair_baseline_unavailable"
    stats["asof"] = "2026-12-18"
    assert run((contracts, books, stats))[1] is None


def test_held_entry_baseline_is_frozen_and_legacy_is_not_migrated():
    contracts, books, stats = data()
    stats["mean"] += .0015
    _, (_, fill) = run((contracts, books, stats))
    pos = {"state": "long", "entry": fill}
    legacy, result = run((contracts, books, stats), {"state": "long", "entry": {"z": -3}})
    assert result is None and legacy["reason"] == "legacy_position_requires_reconciliation"
    books["TXFA7"] = Book(NOW, 39050, 39051, 2, 2)
    check, (decision, close) = run((contracts, books, stats), pos)
    assert decision.state == "flat" and check["action"] == "sell"
    assert close["twn_code"] == fill["twn_code"] and close["baseline"] == fill["baseline"]
    del books["TWN.2701"]
    assert run((contracts, books, stats), pos)[0]["reason"] == "held_contract_depth_unavailable"


def test_legacy_mtwn_bridge_cannot_masquerade_as_twn():
    row = {"month": "202612", "code": "MTWN.2612", "expiry": "2026-12-30T13:50:00+08:00"}
    with pytest.raises(ValueError):
        sgx_inputs({"schema_version": 1, "source": "sgx_mdc_exchange_depth",
                    "published_at": NOW.isoformat(), "contracts": [row]}, NOW, root="TWN")


def test_held_exit_batches_by_available_depth():
    contracts, books, stats = data()
    stats["mean"] += .0015
    _, (_, fill) = run((contracts, books, stats))
    pos = {"state": "short", "entry": fill, "remaining": {"txf": 1, "twn": 1, "mtwn": 8}}
    # 做空平倉 = z <= entry_z - 1.5：壓低 TXF 使價差回歸
    books["TXFA7"] = Book(NOW, 38600, 38601, 2, 2)
    # MTWN 買方深度只有 3 → 本輪只平 3 口（分批，不再整筆 blocked）
    books["MTWN.2701"] = Book(NOW, 3300, 3300.25, 3, 3)
    check, (decision, close) = run((contracts, books, stats), pos)
    assert decision.state == "flat" and decision.reason == "revert"
    assert close["exec_qty"] == {"txf": 1, "twn": 1, "mtwn": 3}
    assert close["remaining"] == {"txf": 1, "twn": 1, "mtwn": 8}
    # 三腿深度全 0 → 仍 blocked（不出無米之炊）
    for code in ("TXFA7", "TXFB7", "TWN.2612", "TWN.2701", "TWN.2702",
                 "MTWN.2612", "MTWN.2701", "MTWN.2702"):
        books[code] = Book(NOW, 3300, 3300.25, 0, 0)
    check2, result2 = run((contracts, books, stats), pos)
    assert check2["reason"] == "held_exit_depth_insufficient" and result2 is None


def test_stop_exit_forces_at_least_one_per_leg():
    contracts, books, stats = data()
    stats["mean"] += .0015
    _, (_, fill) = run((contracts, books, stats))
    pos = {"state": "short", "entry": fill, "remaining": {"txf": 1, "twn": 1, "mtwn": 8}}
    # 停損訊號：做空 = spread 漲超過 -3%（把 TXF 拉高、放大價差）
    books["TXFA7"] = Book(NOW, 50000, 50001, 0, 1)   # 深度不足（ask 1）但停損輪次至少出 1
    books["MTWN.2701"] = Book(NOW, 3300, 3300.25, 1, 1)
    check, (decision, close) = run((contracts, books, stats), pos)
    assert decision.reason == "stop"
    assert close["exec_qty"]["txf"] == 1 and close["exec_qty"]["mtwn"] == 1


def test_monitor_without_twn_depth_fail_closed(tmp_path, monkeypatch):
    from scripts import monitor_spread as monitor

    _, books, _ = data()
    from tw_futures.monitor.quote_source import Quote
    quote = Quote(39000, 39001, "TXFA7", "TWN.2612", 3300, True, FX, NOW.isoformat(), txf_books=books)
    monkeypatch.setattr(monitor, "TWN_DEPTH", tmp_path / "no-twn.json")
    monkeypatch.setattr(monitor, "MTWN_DEPTH", tmp_path / "no-mtwn.json")
    check, decision, books = monitor.check_execution(quote, {"state": "flat"}, NOW, {"asof": "2026-12-17", "mean": 0.1, "std": 0.0003})
    assert decision is None and check["reason"] == "sgx_exchange_depth_unavailable"
    path = tmp_path / "spread_signal.json"
    path.write_text(json.dumps({"signal": "old long", "pre_alert": True, "z": 3.2}), encoding="utf-8")
    monkeypatch.setattr(monitor, "OUT_JSON", path)
    monitor.touch_heartbeat(NOW.isoformat(), "evaluation_failed")
    actual = json.loads(path.read_text(encoding="utf-8"))
    # 2026-12-28 起：評估失敗/休市時 spread/z 也寫 None，避免圖表顯示過期訊號
    assert actual["signal"] is None and not actual["pre_alert"] and actual["z"] is None
    assert actual["execution_check"]["reason"] == "evaluation_failed"


def test_monthly_txf_ignores_alias_and_expiry_cutoff_rolls_into_next_month():
    candidates = monthly_txf([SimpleNamespace(code=code, delivery_month="202612", delivery_date="2026/12/16")
                              for code in ("TXFL6", "TXFR1", "TX1L6")])
    assert list(candidates) == ["TXFL6"]
    assert candidates["TXFL6"][0].expiry.isoformat() == "2026-12-16T13:30:00+08:00"
    contracts, books, stats = data()
    now = candidates["TXFL6"][0].expiry
    assert [c.code for c in active_months([candidates["TXFL6"][0], *contracts], "TXF", now)] == ["TXFA7", "TXFB7"]
    now = contracts[2].expiry - timedelta(hours=23)
    books = {k: Book(now, b.bid, b.ask, b.bid_size, b.ask_size) for k, b in books.items()}
    books["TWN.2701"] = Book(now, 3300, 3300.25, 0, 0)
    assert run((contracts, books, stats), now=now)[0]["reason"] == "no_liquid_synchronized_pair"
