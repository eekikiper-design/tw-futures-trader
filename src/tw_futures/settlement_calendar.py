"""跨市場（TXF × TWN）結算/換月日曆核對。

- TXF（台指期）：最後交易日 = 該月**第三個星期三**（現金交割，13:30 收）。
- TWN（富台指）：最後交易日 = 該月**倒數第二個台灣營業日**。

兩者到期日錯開約一週半（例：2026-12 TXF 12/16、TWN 12/30）。
用途：核對各腿契約的 expiry 是否落在正確的結算日，供換月/共同交易日曆對照。
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Iterable, Optional


def txf_settlement_date(year: int, month: int) -> date:
    """台指期最後交易日 = 該月第三個星期三。"""
    first = date(year, month, 1)
    # weekday(): Mon=0 ... Sun=6；星期三 = 2
    first_wed = first + timedelta(days=(2 - first.weekday()) % 7)
    return first_wed + timedelta(days=14)  # 第三個星期三


def twn_settlement_date(year: int, month: int, trading_dates: Optional[Iterable[date]] = None) -> date:
    """富台指最後交易日 = 該月倒數第二個台灣營業日。

    有交易日曆（休市已剔除）時用日曆；否則用週一至週五近似。
    """
    if trading_dates is not None:
        month_days = sorted(d for d in trading_dates if d.year == year and d.month == month)
        if len(month_days) >= 2:
            return month_days[-2]
    last = date(year, month, calendar.monthrange(year, month)[1])
    d, count = last, 0
    while True:
        if d.weekday() < 5:  # Mon-Fri
            count += 1
            if count == 2:
                return d
        d -= timedelta(days=1)


def verify_expiry(root: str, month: str, expiry_date: date,
                  trading_dates: Optional[Iterable[date]] = None) -> dict:
    """核對某契約的 expiry 是否落在正確結算日。month 為 YYYYMM 字串。"""
    year, m = int(month[:4]), int(month[4:6])
    expected = txf_settlement_date(year, m) if root == "TXF" else twn_settlement_date(year, m, trading_dates)
    return {"root": root, "month": month, "expiry": expiry_date.isoformat(),
            "expected": expected.isoformat(), "ok": expiry_date == expected}
