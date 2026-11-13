from datetime import datetime

from tw_futures.constants import TAIPEI
from tw_futures.models import Bar
from tw_futures.strategy import create_strategy, list_strategies, strategy_grids


def bar(day, hh, mm, close, high=None, low=None, volume=100.0):
    high = close + 0.5 if high is None else high
    low = close - 0.5 if low is None else low
    return Bar(
        "2330",
        datetime(2026, 1, 5 + day, hh, mm, tzinfo=TAIPEI),
        close,
        high,
        low,
        close,
        volume,
    )


def prior_day_bars():
    bars = []
    for i in range(60):
        minutes = 8 * 60 + 45 + i * 5
        hh, mm = divmod(minutes, 60)
        price = 95 + (i % 21) * 0.5
        bars.append(bar(0, hh, mm, price, high=price + 0.5, low=price - 0.5))
    return bars


def next_day_bars(open_price=110.0):
    bars = [
        bar(1, 8, 50, open_price - 0.5, high=open_price, low=open_price - 1),
        bar(1, 8, 55, open_price - 1.5, high=open_price - 1, low=open_price - 2),
        bar(1, 9, 0, 103.5, high=104, low=103),
    ]
    for minutes in range(9 * 60 + 5, 10 * 60 + 20, 5):
        hh, mm = divmod(minutes, 60)
        bars.append(bar(1, hh, mm, 101.0, high=101.5, low=100.5))
    return bars


def test_mp80_sell_signal_after_two_confirmations():
    strategy = create_strategy("market_profile_80", {})
    for item in prior_day_bars():
        assert strategy.on_bar(item, None) is None

    signal = None
    for item in next_day_bars():
        signal = strategy.on_bar(item, None)
        if signal is not None:
            break

    assert signal is not None
    assert signal.action == "sell"
    assert signal.stop_distance > 0
    assert signal.take_profit_distance > 0
    assert "MP80" in signal.reason


def test_mp80_no_signal_when_open_inside_value_area():
    strategy = create_strategy("market_profile_80", {})
    for item in prior_day_bars():
        strategy.on_bar(item, None)

    signal = None
    for item in next_day_bars(open_price=100.0):
        signal = strategy.on_bar(item, None)
        if signal is not None:
            break
    assert signal is None


def test_mp80_registry_and_grid():
    assert "market_profile_80" in list_strategies()
    grid = strategy_grids()["market_profile_80"]
    assert "confirmation_periods" in grid
    assert "target_mode" in grid
