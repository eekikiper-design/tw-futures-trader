#!/usr/bin/env python3
"""價差監控 watchdog：檢查 monitor 心跳是否正常，異常時 Telegram 告警。

讀 reports/sgx/spread_signal.json 的 heartbeat（監控每分鐘更新一次）。
交易時段（日盤 08:45~13:45 ＋ 夜盤 15:00~05:00）內若心跳超過 5 分鐘沒更新
→ 監控可能掛了 → 告警。

時段判斷與 monitor_spread 共用 src/tw_futures/data/session.py 的 in_monitor_window，
避免兩邊漂移，確保：
  1) 交易時段內（夜盤 15:00~05:00；日盤由 DAY_SESSION_ENABLED 開關）不會漏檢測；
  2) 午休／換場空檔（13:45~15:00、05:00~08:45）不會被誤報成「心跳停滯」。

用法：python scripts/watchdog_spread.py
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path("src").resolve()))
from tw_futures.data.calendar import load_trading_dates  # noqa: E402
from tw_futures.data.session import in_monitor_window, session_start  # noqa: E402
from tw_futures.monitor.executable import MAX_AGE_SEC, TAIPEI  # noqa: E402

SIGNAL = Path("reports/sgx/spread_signal.json")
STALE_MIN = 5  # 心跳超過 5 分鐘視為 stale
SESSION_START_GRACE_MIN = 3  # 開盤後 3 分鐘內，容許 monitor 還沒寫出第一筆心跳
ALERT_COOLDOWN_SEC = 1800  # 同一 issue 30 分鐘內不重複告警（止住每 5 分鐘洗版）
ALERT_STATE = Path("data/sgx/watchdog_alert_state.json")
# 常態 blocked（不告警）：休市／夜盤流動性不足／換月近月資料不足
NORMAL_BLOCKED_REASONS = {"market_closed", "no_liquid_synchronized_pair", "near_next_metadata_unavailable"}


def send_telegram(text: str) -> bool:
    load_dotenv(".env")
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        return False
    import urllib.parse
    import urllib.request
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode()
    with urllib.request.urlopen(url, data=data, timeout=10):
        return True


def _load_alert_state() -> dict:
    try:
        return json.loads(ALERT_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_alert_state(state: dict) -> None:
    ALERT_STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = ALERT_STATE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, ALERT_STATE)


def _taipei_time(value: str) -> datetime:
    ts = datetime.fromisoformat(value)
    return ts.astimezone(TAIPEI) if ts.tzinfo else ts.replace(tzinfo=TAIPEI)


def health_issue(signal: dict, now: datetime) -> str | None:
    try:
        hb = _taipei_time(signal["heartbeat"])
        if not 0 <= (now - hb).total_seconds() <= STALE_MIN * 60:
            return "heartbeat_out_of_range"
        check = signal["execution_check"]
        # 非 ready 要分兩種：休市/換場（market_closed）是常態，不告警；
        # 評估失敗（evaluation_failed／深度缺檔／baseline 不可用）是監控故障 → 告警。
        # 2026-12-23 夜盤中斷教訓：monitor 錯誤路徑會刷新心跳但 signal=None，
        # 舊邏輯把 status!=ready 一律當常態，導致整夜斷線沒告警。
        if check.get("status") != "ready":
            reason = check.get("reason", "")
            # 常態（不告警）：market_closed（休市/換場）、no_liquid_synchronized_pair（夜盤流動性不足）、
            # near_next_metadata_unavailable（換月近月資料不足）。
            # 監控故障（告警）：evaluation_failed／深度缺檔／baseline 不可用等（2026-12-28 教訓：
            # held_contract_depth_unavailable 持續整天沒告警會導致保證金檢核失敗）。
            if reason and reason not in NORMAL_BLOCKED_REASONS:
                return f"evaluation_blocked:{reason}"
            return None
        evaluated = _taipei_time(check["evaluated_at"])
        if not 0 <= (now - evaluated).total_seconds() <= STALE_MIN * 60:
            return "evaluation_out_of_range"
        times = check["quote_times"]
        if not isinstance(times, list) or len(times) != 2:
            return "missing_leg_timestamps"
        if any(not 0 <= (evaluated - _taipei_time(ts)).total_seconds() <= MAX_AGE_SEC
               for ts in times):
            return "leg_stale_at_evaluation"
    except (AttributeError, KeyError, TypeError, ValueError):
        return "missing_or_invalid_market_evidence"
    return None


def write_health_snapshot(signal: dict, now: datetime, issue: str) -> None:
    """告警時寫一份健康快照，供後續 AI／人工診斷根因。"""
    snap = {
        "at": now.isoformat(timespec="seconds"),
        "issue": issue,
        "signal_heartbeat": signal.get("heartbeat"),
        "signal_ts": signal.get("ts"),
        "execution_check": signal.get("execution_check"),
    }
    out = Path("data/sgx/health_snapshot.json")
    tmp = out.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, out)


def main() -> int:
    now = datetime.now(TAIPEI)
    wall = now.replace(tzinfo=None)
    trading_days = load_trading_dates()
    # 非交易日 / 非交易時段（夜盤＋日盤以外）不告警
    if not in_monitor_window(wall, trading_days):
        print(f"{now:%H:%M} 非交易時段，跳過")
        return 0

    # 開盤寬限：剛開盤 monitor 可能還沒寫出第一筆心跳，先不告警
    s_open = session_start(wall)
    if s_open is not None and (wall - s_open).total_seconds() < SESSION_START_GRACE_MIN * 60:
        print(f"{now:%H:%M} 開盤寬限，跳過")
        return 0

    try:
        sig = json.loads(SIGNAL.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        sig = {}
    issue = health_issue(sig, now)
    if issue:
        # 冷卻去重：同一 issue 在 ALERT_COOLDOWN_SEC 內不重複告警
        st = _load_alert_state()
        now_ts = time.time()
        if issue == st.get("issue") and now_ts - st.get("last_alert", 0) < ALERT_COOLDOWN_SEC:
            print(f"⚠️ 健康檢查未過（冷卻中，略過重複告警）：{issue}")
            return 1
        write_health_snapshot(sig, now, issue)
        msg = f"⚠️ 價差監控未通過健康檢查：{issue}"
        print(msg)
        send_telegram(msg)
        _save_alert_state({"issue": issue, "last_alert": now_ts})
        return 1
    # 恢復：清除告警狀態（下次再出問題時視為「新發生」，立即告警）
    if _load_alert_state().get("issue"):
        _save_alert_state({})
    print("✅ 心跳及最近一次 PAPER 雙腿行情檢查通過")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
