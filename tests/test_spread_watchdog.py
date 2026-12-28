from datetime import datetime

from scripts.watchdog_spread import health_issue


def test_healthy_heartbeat_cannot_hide_stale_leg():
    now = datetime.fromisoformat("2026-12-18T14:05:00+00:00")
    signal = {"heartbeat": "2026-12-18T22:05:00", "ts": "2026-12-18T22:05:00",
              "execution_check": {"status": "ready", "evaluated_at": "2026-12-18T22:05:00+08:00", "quote_times": [
                  "2026-12-18T22:04:58+08:00", "2026-12-18T22:04:59+08:00"]}}
    assert health_issue(signal, now) is None
    signal["execution_check"]["quote_times"][1] = "2026-12-18T22:03:00+08:00"
    assert health_issue(signal, now) == "leg_stale_at_evaluation"
    signal["execution_check"] = {"status": "blocked", "reason": "fx_unavailable"}
    # 2026-12-28 起：只有 market_closed 是常態，其餘 blocked 原因都告警
    assert health_issue(signal, now) == "evaluation_blocked:fx_unavailable"
    assert health_issue({"heartbeat": signal["heartbeat"]}, now) == "missing_or_invalid_market_evidence"


def test_evaluation_failure_is_alerted():
    """2026-12-23 夜盤中斷教訓：monitor 錯誤路徑會刷新心跳但 evaluation_failed，
    必須告警，不能當成 blocked 常態。"""
    now = datetime.fromisoformat("2026-12-23T14:05:00+00:00")
    signal = {"heartbeat": "2026-12-23T22:05:00", "ts": "2026-12-23T13:45:11",
              "execution_check": {"status": "blocked", "reason": "evaluation_failed"}}
    assert health_issue(signal, now) == "evaluation_blocked:evaluation_failed"
    signal["execution_check"]["reason"] = "market_closed"
    assert health_issue(signal, now) is None  # 休市仍屬常態，不告警
