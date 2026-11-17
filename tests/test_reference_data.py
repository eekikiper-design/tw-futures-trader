from scripts.fetch_reference_data import fee_schedule, position_limit


def test_position_limit_numeric():
    rows = [{"Contract": "CA", "Tier": "1", "StockName": "南亞", "StockCode": "1303", "StockFuturesFlag": "Y", "StockOptionsFlag": "Y", "Individual": "8000", "Institution/Proprietary": "24000", "MarketMaker": "60000"}]
    frame = position_limit(rows)
    assert frame.iloc[0]["Individual"] == 8000
    assert frame.iloc[0]["institution_proprietary"] == 24000


def test_fee_schedule_tax_rate():
    rows = [{"Contract": "TX", "TransactionFee": "12", "ClearingFee": "8", "SettlementFee": "8", "FuturesTransactionTaxRate": "0.00002 "}]
    frame = fee_schedule(rows)
    assert abs(frame.iloc[0]["transaction_tax_rate"] - 0.00002) < 1e-9
