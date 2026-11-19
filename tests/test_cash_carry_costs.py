from tw_futures.cash_carry_costs import breakdown


def test_stock_explicit_costs():
    b = breakdown(1_000_000, "stock", futures_contracts=1)
    # 顯性 = 399 + 399 + 3000 + 40 + 40 = 3878
    assert b["buy_fee"] == 399.0
    assert b["sell_tax"] == 3000.0
    assert b["futures_tax"] == 40.0
    assert b["futures_commission"] == 40.0
    assert abs(b["explicit"] - 3878.0) < 0.01


def test_etf_explicit_costs():
    b = breakdown(1_000_000, "etf", futures_contracts=5)
    # 顯性 = 399 + 399 + 1000 + 40 + 100 = 1938
    assert b["sell_tax"] == 1000.0
    assert b["futures_commission"] == 100.0
    assert abs(b["explicit"] - 1938.0) < 0.01


def test_total_includes_slippage():
    b = breakdown(1_000_000, "stock")
    assert b["total"] > b["explicit"]
    assert b["slippage"] == 1500.0  # 0.15% 修正值
