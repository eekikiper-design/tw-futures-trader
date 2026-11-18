from tw_futures.research.margin_sim import simulate_short_futures


def test_surge_with_thin_buffer_forces_liquidation():
    # 單月暴漲 25%，薄緩衝 5%（接近只放原始保證金）→ 強制平倉
    entry = 100.0
    prices = [100, 105, 110, 115, 120, 125]  # +25%
    dates = ["d0", "d1", "d2", "d3", "d4", "d5"]
    r = simulate_short_futures(prices, dates, entry, multiplier=2000, buffer_rate=0.05)
    assert r.forced_liquidation is True
    assert r.liq_price is not None


def test_thick_buffer_survives():
    entry = 100.0
    prices = [100, 105, 110, 115, 120, 125]
    dates = ["d0", "d1", "d2", "d3", "d4", "d5"]
    r = simulate_short_futures(prices, dates, entry, multiplier=2000, buffer_rate=0.35)
    # 25% 漲幅：虧 25%*notional，保證金 13.5%+35%=48.5%，維持 10.35% → 仍 > 維持
    assert r.forced_liquidation is False


def test_flat_survives():
    r = simulate_short_futures([100]*6, ["d0"]*6, 100.0, 2000, buffer_rate=0.25)
    assert r.forced_liquidation is False
    assert r.final_futures_pnl == 0.0
