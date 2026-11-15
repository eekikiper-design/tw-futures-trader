from datetime import date

from tw_futures.intel.finmind import parse_finmind_long, parse_finmind_price


def test_parse_finmind_dealer_components():
    rows = [
        {"date": "2026-11-02", "name": "Foreign_Investor", "buy": 1000, "sell": 300},
        {"date": "2026-11-02", "name": "Investment_Trust", "buy": 200, "sell": 50},
        {"date": "2026-11-02", "name": "Dealer_self", "buy": 80, "sell": 30},
        {"date": "2026-11-02", "name": "Dealer_Hedging", "buy": 20, "sell": 60},
        {"date": "2026-11-02", "name": "Foreign_Dealer_Self", "buy": 999, "sell": 0},
    ]
    flows = parse_finmind_long(rows, "2330")
    assert len(flows) == 1
    f = flows[0]
    assert f.date == date(2026, 11, 2)
    assert f.foreign_net_shares == 700
    assert f.trust_net_shares == 150
    assert f.dealer_net_shares == 10
    assert f.total_net_shares == 860


def test_parse_finmind_legacy_dealer_does_not_double_count():
    rows = [
        {"date": "2010-01-04", "name": "Foreign_Investor", "buy": 100, "sell": 20},
        {"date": "2010-01-04", "name": "Dealer", "buy": 50, "sell": 10},
        {"date": "2010-01-04", "name": "Dealer_self", "buy": 999, "sell": 0},
    ]
    flows = parse_finmind_long(rows, "2330")
    assert flows[0].dealer_net_shares == 40


def test_parse_finmind_price_columns():
    rows = [
        {"date": "2026-11-02", "stock_id": "2330", "open": 100, "max": 103, "min": 99, "close": 102, "Trading_Volume": 1000},
        {"date": "2026-11-03", "stock_id": "2330", "open": 102, "max": 104, "min": 101, "close": 103, "Trading_Volume": 900},
    ]
    prices = parse_finmind_price(rows, "2330")
    assert prices[0]["high"] == 103
    assert prices[0]["low"] == 99
    assert prices[0]["volume"] == 1000
    assert prices[1]["date"] == "2026-11-03"
