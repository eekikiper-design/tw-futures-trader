from scripts.fetch_margin_rates import normalize, parse_rate


def test_parse_rate():
    assert parse_rate("15.00%") == 0.15
    assert parse_rate("10.35%") == 0.1035


def test_normalize_rows():
    rows = [{
        "Contract": "CAF", "UnderlyingSecurityCode": "1303", "ContractName": "南亞期貨",
        "UnderlyingOfSingleStockFutures": "南亞塑膠工業股份有限公司", "GroupLevel": "級距3",
        "ClearingMarginRate": "15.00%", "MaintenanceMarginRate": "15.53%", "InitialMarginRate": "20.25%", "Date": "20261116",
    }]
    frame = normalize(rows)
    assert frame.iloc[0]["initial_rate"] == 0.2025
    assert frame.iloc[0]["underlying_code"] == "1303"
