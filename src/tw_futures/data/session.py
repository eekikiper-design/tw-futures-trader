"""台灣期貨（台指期 TXF / 富台指 TWN）價差監控的交易時段判斷——共用函式。

單一真相來源（single source of truth）：`monitor_spread.py` 與 `watchdog_spread.py`
都引用這裡，避免兩邊時段判斷漂移，造成「有交易卻沒檢測」或「休市誤報」。

時段以主機本地時間 Asia/Taipei（UTC+8）為準：
  - 夜盤 15:00~05:00（含週五夜盤跨週六凌晨）
  - 日盤 08:45~13:45 —— 已重開（2026-12-15）：富台指改用 MDC 即時報價，
    不再用 yfinance（日盤會凍結 ~15 分鐘，曾 4 小時誤觸發 6 筆）。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

# 日盤已重開：MDC 即時富台指報價已接通（2026-12-15），不再有 yfinance 日盤凍結問題。
DAY_SESSION_ENABLED = True


def session_owner(now: datetime) -> date:
    """交易「所屬交易日」：日盤＋夜盤 15:00 後屬當日；凌晨 00:00~05:00 屬前一日夜盤。"""
    if now.hour >= 5:
        return now.date()
    return (now - timedelta(days=1)).date()


def in_monitor_window(now: datetime, trading_days: set | None = None) -> bool:
    """是否在價差監控時段。

    夜盤 15:00~05:00 一定涵蓋；日盤 08:45~13:45 視 `DAY_SESSION_ENABLED` 而定（目前關閉）。

    trading_days 為交易日曆（set[date]）；有提供時同時排除週末與休市假日，
    未提供或空集合時只排除週末。
    """
    hour = now.hour
    minute = now.minute
    in_night = hour >= 15 or hour < 5
    in_day = DAY_SESSION_ENABLED and (
        (hour == 8 and minute >= 45) or (9 <= hour <= 12) or (hour == 13 and minute <= 45)
    )
    if not (in_night or in_day):
        return False
    owner = session_owner(now)
    if trading_days:
        return owner in trading_days
    return owner.weekday() < 5


def session_start(now: datetime) -> datetime | None:
    """最近一次交易時段開盤時刻（夜盤 15:00 / 日盤 08:45），供 watchdog 開盤寬限判斷。"""
    day_open = now.replace(hour=8, minute=45, second=0, microsecond=0)
    night_open = now.replace(hour=15, minute=0, second=0, microsecond=0)
    if now.hour < 5:  # 凌晨屬前一日夜盤 → 夜盤開盤是前一天 15:00
        night_open -= timedelta(days=1)
    opens = [night_open]
    if DAY_SESSION_ENABLED:
        opens.append(day_open)
    opens = [o for o in opens if o <= now]
    return max(opens) if opens else None
