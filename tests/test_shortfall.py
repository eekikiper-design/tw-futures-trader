from tw_futures.shortfall import scenario_table, shortfall_bps, simulate_fill


def test_shortfall_sign():
    # BUY 買貴：fill > ref → shortfall 正
    assert shortfall_bps("BUY", 1, 100, 101, 10) == 100.0
    # SELL 賣便宜：fill < ref → shortfall 正
    assert shortfall_bps("SELL", 1, 100, 99, 10) == 100.0


def test_simulate_fill_direction():
    buy = simulate_fill("BUY", 100, 1, slippage_ticks=1)
    sell = simulate_fill("SELL", 100, 1, slippage_ticks=1)
    assert buy["fill_price"] > 100
    assert sell["fill_price"] < 100


def test_scenario_table():
    rows = scenario_table(100, 1, 10, 1, "BUY")
    assert len(rows) == 12
    assert rows[0]["shortfall_twd"] == 0.0
