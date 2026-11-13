from datetime import datetime, timedelta

import pytest

from tw_futures.constants import TAIPEI
from tw_futures.models import Bar, Signal
from tw_futures.strategy.base import Strategy
from tw_futures.strategy.stop_overlay import StopOverlayStrategy


class DummyStrategy(Strategy):
    name = "dummy"

    def on_bar(self, bar, position=None):
        return Signal(
            symbol=bar.symbol,
            action="buy",
            reason="dummy",
            stop_distance=1.0,
            take_profit_distance=2.0,
        )


def make_bars(count=20):
    bars = []
    for i in range(count):
        bars.append(
            Bar(
                "2330",
                datetime(2026, 1, 5, 9, 0, tzinfo=TAIPEI) + timedelta(minutes=5 * i),
                100.0,
                101.0,
                99.0,
                100.0,
                100.0,
            )
        )
    return bars


def test_overlay_atr_stop_and_rr():
    strategy = StopOverlayStrategy(
        DummyStrategy(), stop_mode="atr", stop_atr=2.0, rr=3.0
    )
    signal = None
    for bar in make_bars(20):
        signal = strategy.on_bar(bar, None)
    assert signal is not None
    assert signal.stop_distance == pytest.approx(4.0)
    assert signal.take_profit_distance == pytest.approx(12.0)


def test_overlay_strategy_stop_with_rr():
    strategy = StopOverlayStrategy(
        DummyStrategy(), stop_mode="strategy", rr=3.0
    )
    signal = strategy.on_bar(make_bars(1)[0], None)
    assert signal is not None
    assert signal.stop_distance == pytest.approx(1.0)
    assert signal.take_profit_distance == pytest.approx(3.0)


def test_overlay_swing_stop():
    strategy = StopOverlayStrategy(
        DummyStrategy(), stop_mode="swing", swing_bars=3, buffer_atr=0.0, rr=2.0
    )
    bars = make_bars(3)
    last = bars[-1]
    bars[-1] = Bar(
        last.symbol, last.ts, last.open, last.high, 98.0, last.close, last.volume
    )
    signal = None
    for bar in bars:
        signal = strategy.on_bar(bar, None)
    assert signal is not None
    assert signal.stop_distance == pytest.approx(2.0)
    assert signal.take_profit_distance == pytest.approx(4.0)
