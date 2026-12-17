"""共用交易時段判斷（src/tw_futures/data/session.py）的單元測試。

鎖住日夜盤邊界行為，避免 monitor_spread / watchdog_spread 兩邊再漂移。

日盤已於 2026-12-15 重開（DAY_SESSION_ENABLED=True，富台指改用 MDC 即時報價），
本測試反映「日夜盤都監控」的現況。

2026-12-04 週五、12-05 週六、12-06 週日、12-07 週一、12-08 週二。
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from tw_futures.data import session


def test_session_owner_day_and_night():
    # 日盤＋夜盤 15:00 後屬當日
    assert session.session_owner(datetime(2026, 12, 8, 15, 0)) == date(2026, 12, 8)
    assert session.session_owner(datetime(2026, 12, 8, 8, 45)) == date(2026, 12, 8)
    # 凌晨 00:00~04:59 屬前一日夜盤
    assert session.session_owner(datetime(2026, 12, 8, 0, 0)) == date(2026, 12, 7)
    assert session.session_owner(datetime(2026, 12, 8, 4, 59)) == date(2026, 12, 7)
    # 05:00 起切回當日
    assert session.session_owner(datetime(2026, 12, 8, 5, 0)) == date(2026, 12, 8)


def test_in_monitor_window_both_sessions():
    # 夜盤 15:00~05:00 涵蓋
    assert session.in_monitor_window(datetime(2026, 12, 8, 15, 0), set()) is True
    assert session.in_monitor_window(datetime(2026, 12, 8, 23, 59), set()) is True
    # 跨日：週二凌晨 00:00~04:59 屬週一夜盤（週一為交易日）
    assert session.in_monitor_window(datetime(2026, 12, 8, 0, 0), set()) is True
    assert session.in_monitor_window(datetime(2026, 12, 8, 4, 59), set()) is True
    # 05:00 夜盤收盤後、日盤開盤前（05:00~08:44）→ 非監控時段
    assert session.in_monitor_window(datetime(2026, 12, 8, 5, 0), set()) is False
    assert session.in_monitor_window(datetime(2026, 12, 8, 8, 44), set()) is False
    # 日盤已重開（DAY_SESSION_ENABLED=True）：08:45~13:45 涵蓋
    assert session.in_monitor_window(datetime(2026, 12, 8, 8, 45), set()) is True
    assert session.in_monitor_window(datetime(2026, 12, 8, 12, 0), set()) is True
    assert session.in_monitor_window(datetime(2026, 12, 8, 13, 45), set()) is True
    # 午休 13:45~15:00 → 非監控時段
    assert session.in_monitor_window(datetime(2026, 12, 8, 13, 46), set()) is False
    assert session.in_monitor_window(datetime(2026, 12, 8, 14, 59), set()) is False


def test_friday_night_crosses_into_saturday():
    # 週五夜盤（15:00~23:59）→ 屬週五，交易日
    assert session.in_monitor_window(datetime(2026, 12, 4, 20, 0), set()) is True
    # 週六凌晨（00:00~04:59）→ 屬週五夜盤，交易日
    assert session.in_monitor_window(datetime(2026, 12, 5, 1, 0), set()) is True
    assert session.session_owner(datetime(2026, 12, 5, 1, 0)) == date(2026, 12, 4)
    # 週日凌晨（00:00~04:59）→ 屬週六（非交易日）→ 不監控
    assert session.in_monitor_window(datetime(2026, 12, 6, 1, 0), set()) is False


def test_in_monitor_window_respects_trading_days():
    trading_days = {date(2026, 12, 8)}  # 僅週二為交易日
    # 夜盤時段但交易日曆內 → True
    assert session.in_monitor_window(datetime(2026, 12, 8, 20, 0), trading_days) is True
    # 夜盤時段但不在交易日曆（週一 15:00）→ False
    assert session.in_monitor_window(datetime(2026, 12, 7, 15, 0), trading_days) is False


def test_day_session_toggle(monkeypatch):
    # 預設 True → 日盤監控
    assert session.in_monitor_window(datetime(2026, 12, 8, 10, 0), set()) is True
    # 關閉日盤後 → 日盤不監控，夜盤仍涵蓋
    monkeypatch.setattr(session, "DAY_SESSION_ENABLED", False)
    assert session.in_monitor_window(datetime(2026, 12, 8, 10, 0), set()) is False
    assert session.in_monitor_window(datetime(2026, 12, 8, 20, 0), set()) is True
    # 重開日盤後 → 08:45~13:45 涵蓋，邊界正確
    monkeypatch.setattr(session, "DAY_SESSION_ENABLED", True)
    assert session.in_monitor_window(datetime(2026, 12, 8, 8, 45), set()) is True
    assert session.in_monitor_window(datetime(2026, 12, 8, 12, 0), set()) is True
    assert session.in_monitor_window(datetime(2026, 12, 8, 13, 45), set()) is True
    assert session.in_monitor_window(datetime(2026, 12, 8, 8, 44), set()) is False
    assert session.in_monitor_window(datetime(2026, 12, 8, 13, 46), set()) is False
    # 夜盤仍涵蓋
    assert session.in_monitor_window(datetime(2026, 12, 8, 20, 0), set()) is True


def test_session_start():
    # 夜盤 → 當日 15:00
    assert session.session_start(datetime(2026, 12, 8, 16, 0)) == datetime(2026, 12, 8, 15, 0)
    assert session.session_start(datetime(2026, 12, 8, 23, 59)) == datetime(2026, 12, 8, 15, 0)
    # 凌晨跨日 → 前一日 15:00
    assert session.session_start(datetime(2026, 12, 8, 1, 0)) == datetime(2026, 12, 7, 15, 0)
    # 日盤開盤後（含午休 13:45~14:59）→ 最近開盤是當日 08:45
    assert session.session_start(datetime(2026, 12, 8, 8, 45)) == datetime(2026, 12, 8, 8, 45)
    assert session.session_start(datetime(2026, 12, 8, 12, 0)) == datetime(2026, 12, 8, 8, 45)
    assert session.session_start(datetime(2026, 12, 8, 14, 59)) == datetime(2026, 12, 8, 8, 45)
    # 日盤開盤前（05:00~08:44）→ 無開盤（「今天」的日盤 08:45 與夜盤 15:00 都還沒到）→ None
    assert session.session_start(datetime(2026, 12, 8, 8, 0)) is None


def test_session_start_with_day_enabled(monkeypatch):
    monkeypatch.setattr(session, "DAY_SESSION_ENABLED", True)
    # 日盤 → 當日 08:45
    assert session.session_start(datetime(2026, 12, 8, 12, 0)) == datetime(2026, 12, 8, 8, 45)
    # 午休 → 最近的開盤是當日日盤 08:45（夜盤 15:00 還沒到）
    assert session.session_start(datetime(2026, 12, 8, 14, 0)) == datetime(2026, 12, 8, 8, 45)
