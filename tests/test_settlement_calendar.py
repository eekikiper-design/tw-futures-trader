"""跨市場結算日曆核對測試。"""
from datetime import date

from tw_futures.settlement_calendar import txf_settlement_date, twn_settlement_date, verify_expiry


def test_txf_third_wednesday():
    assert txf_settlement_date(2026, 12) == date(2026, 12, 16)  # 12/16（第三個星期三）
    assert txf_settlement_date(2027, 1) == date(2027, 1, 20)   # TXFA7


def test_twn_second_last_business_day_weekday():
    # 2026-12：12/31(四)為最後營業日，倒數第二 = 12/30(三)
    assert twn_settlement_date(2026, 12) == date(2026, 12, 30)
    # 2027-01：1/31(日)非營業日，最後=1/29(五)，倒數第二=1/28(四)
    assert twn_settlement_date(2027, 1) == date(2027, 1, 28)


def test_twn_with_trading_dates_respects_holidays():
    # 給定交易日曆，剔除某個平日（模擬休市）→ 倒數第二往前挪
    trading = {date(2026, 12, 28), date(2026, 12, 29), date(2026, 12, 30)}  # 12/31 休市
    assert twn_settlement_date(2026, 12, trading) == date(2026, 12, 29)


def test_verify_expiry():
    r = verify_expiry("TWN", "202612", date(2026, 12, 31))  # placeholder（月底）→ 不符
    assert r["ok"] is False and r["expected"] == "2026-12-30"
    r2 = verify_expiry("TWN", "202701", date(2027, 1, 28))
    assert r2["ok"] is True
