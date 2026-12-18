import json
import sys

from scripts import verify_report


def test_report_cannot_pass_without_entry_exit_and_same_input_replay(tmp_path, monkeypatch):
    monkeypatch.setattr(verify_report, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["verify_report", "--date", "2026-12-18"])
    monkeypatch.setattr(verify_report, "load_trades", lambda: [])
    monkeypatch.setattr(verify_report, "load_summary", lambda: {"trades": 0, "cum_pnl": 0})
    monkeypatch.setattr(verify_report, "load_position", lambda: {"state": "long"})
    monkeypatch.setattr(verify_report, "load_signal", lambda: {
        "ts": "2026-12-18T22:32:00", "z": 2, "spread": .1,
    })
    monkeypatch.setattr(verify_report, "recompute_z", lambda: {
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
    assert checks["position"] == checks["z"] == checks["spread"] == "unknown"


def test_failed_check_still_overrides_inconclusive_checks():
    assert verify_report._overall_status([{"result": "fail"}, {"result": "unknown"}]) == "fail"
    assert verify_report._overall_status([{"result": "skip"}]) == "unknown"
