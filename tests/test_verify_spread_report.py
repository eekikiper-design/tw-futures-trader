import json
import sys

from scripts import verify_report


def test_report_cannot_pass_without_entry_exit_and_same_input_replay(tmp_path, monkeypatch):
    # 2026-12-25 起：z/spread 在「第二軌與 signal 同日」時真的比對（同日可 pass）；
    # position 仍需開倉事件（無事件＋非 flat → unknown）。整體仍 unknown → exit 3。
    monkeypatch.setattr(verify_report, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["verify_report", "--date", "2026-12-18"])
    monkeypatch.setattr(verify_report, "load_trades", lambda: [])
    monkeypatch.setattr(verify_report, "load_summary", lambda: {"trades": 0, "cum_pnl": 0})
    monkeypatch.setattr(verify_report, "load_position", lambda: {"state": "long"})
    monkeypatch.setattr(verify_report, "load_signal", lambda d=None: {
        "ts": "2026-12-18T22:32:00", "z": 2, "spread": .1,
    })
    monkeypatch.setattr(verify_report, "recompute_z", lambda d=None: {
        "asof": "2026-12-18T22:25:00", "z": 2, "spread": .1,
    })
    monkeypatch.setattr(verify_report, "recompute_quality", lambda: {
        "quote_age_sec": None, "log_errors": 0,
    })

    assert verify_report.main() == 3
    output = tmp_path / "reports/daily/2026/12/2026-12-18.review.json"
    review = json.loads(output.read_text(encoding="utf-8"))
    checks = {check["item"]: check["result"] for check in review["checks"]}
    assert review["status"] == "unknown"
    assert checks["trades_count"] == "pass"
    assert checks["position"] == "unknown"          # 無開倉事件＋position=long → 仍 unknown
    assert checks["z"] == "pass"                    # 同日同值 → 真的比對
    assert checks["spread"] == "pass"


def test_position_passes_with_matching_entry_event(tmp_path, monkeypatch):
    # 有開倉事件且方向一致 → position pass
    monkeypatch.setattr(verify_report, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["verify_report", "--date", "2026-12-18"])
    monkeypatch.setattr(verify_report, "load_trades", lambda: [
        {"entry_ts": "2026-12-17T10:00:00", "exit_ts": "", "dir": "short", "pnl": ""},
    ])
    monkeypatch.setattr(verify_report, "load_summary", lambda: {"trades": 0, "cum_pnl": 0})
    monkeypatch.setattr(verify_report, "load_position", lambda: {"state": "short"})
    monkeypatch.setattr(verify_report, "load_signal", lambda d=None: {
        "ts": "2026-12-18T22:32:00", "z": None, "spread": None,
    })
    monkeypatch.setattr(verify_report, "recompute_z", lambda d=None: {})
    monkeypatch.setattr(verify_report, "recompute_quality", lambda: {
        "quote_age_sec": None, "log_errors": 0,
    })

    assert verify_report.main() == 3
    review = json.loads(
        (tmp_path / "reports/daily/2026/12/2026-12-18.review.json").read_text(encoding="utf-8"))
    checks = {check["item"]: check["result"] for check in review["checks"]}
    assert checks["position"] == "pass"


def test_position_fails_when_entry_event_mismatches(tmp_path, monkeypatch):
    # 開倉事件方向 ≠ position.json → fail
    monkeypatch.setattr(verify_report, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["verify_report", "--date", "2026-12-18"])
    monkeypatch.setattr(verify_report, "load_trades", lambda: [
        {"entry_ts": "2026-12-17T10:00:00", "exit_ts": "", "dir": "short", "pnl": ""},
    ])
    monkeypatch.setattr(verify_report, "load_summary", lambda: {"trades": 0, "cum_pnl": 0})
    monkeypatch.setattr(verify_report, "load_position", lambda: {"state": "long"})
    monkeypatch.setattr(verify_report, "load_signal", lambda d=None: {"ts": "", "z": None, "spread": None})
    monkeypatch.setattr(verify_report, "recompute_z", lambda d=None: {})
    monkeypatch.setattr(verify_report, "recompute_quality", lambda: {
        "quote_age_sec": None, "log_errors": 0,
    })

    assert verify_report.main() == 2
    review = json.loads(
        (tmp_path / "reports/daily/2026/12/2026-12-18.review.json").read_text(encoding="utf-8"))
    checks = {check["item"]: check["result"] for check in review["checks"]}
    assert checks["position"] == "fail"


def test_failed_check_still_overrides_inconclusive_checks():
    assert verify_report._overall_status([{"result": "fail"}, {"result": "unknown"}]) == "fail"
    assert verify_report._overall_status([{"result": "skip"}]) == "unknown"
