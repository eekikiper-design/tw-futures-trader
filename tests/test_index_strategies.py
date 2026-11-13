from datetime import datetime, timedelta

from tw_futures.constants import TAIPEI
from tw_futures.models import Bar
from tw_futures.strategy import create_strategy, list_strategies


def bar(day, hh, mm, close, high=None, low=None, volume=100.0):
    high = close + 0.5 if high is None else high
    low = close - 0.5 if low is None else low
    return Bar(
        "MTX",
        datetime(2026, 1, 5 + day, hh, mm, tzinfo=TAIPEI),
        close,
        high,
        low,
        close,
        volume,
    )


def test_opening_range_breakout_buy_signal():
    bars = []
    # OR: 08:50–09:10, 100–102
    for hh, mm in ((8, 50), (8, 55), (9, 0), (9, 5), (9, 10)):
        bars.append(bar(0, hh, mm, 101.0, high=102.0, low=100.0))
    # breakout bar after 09:15
    bars.append(bar(0, 9, 15, 103.0, high=103.5, low=102.5))

    strategy = create_strategy("opening_range_breakout", {"or_minutes": 30})
    signal = None
    for item in bars:
        signal = strategy.on_bar(item, None)
    assert signal is not None
    assert signal.action == "buy"
    assert signal.stop_distance == 35.0
    assert signal.take_profit_distance == 35.0 * 2.4


def test_range_reversal_sell_signal():
    bars = []
    # prior day: high 105 / low 95
    for i in range(5):
        bars.append(bar(0, 9, 0 + 5 * i, 100.0, high=105.0, low=95.0))
    # next day: OR first, then break above PDH, then close back below
    for hh, mm in ((8, 50), (8, 55), (9, 0), (9, 5), (9, 10)):
        bars.append(bar(1, hh, mm, 100.0, high=101.0, low=99.0))
    bars.append(bar(1, 9, 15, 106.0, high=106.0, low=104.0))
    bars.append(bar(1, 9, 20, 104.0, high=106.0, low=103.0))

    strategy = create_strategy(
        "range_reversal", {"max_or_atr": 10.0, "max_breakout_bars": 1}
    )
    signal = None
    for item in bars:
        signal = strategy.on_bar(item, None)
    assert signal is not None
    assert signal.action == "sell"
    assert signal.stop_distance == 30.0
    assert signal.take_profit_distance == 30.0 * 1.25


def test_index_strategy_registry():
    names = list_strategies()
    assert "opening_range_breakout" in names
    assert "range_reversal" in names
