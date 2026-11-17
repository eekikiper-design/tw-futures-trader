from scripts.fetch_contract_adj import normalize_contract_adj, normalize_referred


def test_normalize_contract_adj():
    rows = [{"Contact": "SQ", "StockName": "中信高評級公司債ETF", "StockId": "00772B",
             "CashDividend(CapitalRepayment)NTD/share": "0.14", "StockDividend": "0", "CorporateAction": "除息", "AdjustmentDate": "20260818"}]
    frame = normalize_contract_adj(rows)
    assert frame.iloc[0]["cash_dividend"] == 0.14
    assert frame.iloc[0]["stock_id"] == "00772B"


def test_normalize_referred():
    rows = [{"Date": "20261019", "StockCode": "00772B", "ContractName": "x", "TickerSymbol": "SQF", "DeliveryMonth": "202610", "ReferredOpeningPrice": "32.18"}]
    frame = normalize_referred(rows)
    assert frame.iloc[0]["ticker_symbol"] == "SQF"
