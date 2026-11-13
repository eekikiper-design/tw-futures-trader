from datetime import datetime, timedelta

import pytest

from tw_futures.constants import TAIPEI
from tw_futures.models import Bar, Position
from tw_futures.strategy import create_strategy, list_strategies, strategy_grids
from tw_futures.strategy.pbd import PBDBoxDetector
from tw_futures.strategy.volume_profile import build_volume_profile


def make_bar(i, close, high=None, low=None, volume=100.0, symbol="2330"):
    high = close + 0.2 if high is None else high
    low = close - 0.2 if low is None else low
    return Bar(
        symbol=symbol,
        ts=datetime(2026, 1, 5, 9, 0, tzinfo=TAIPEI) + timedelta(minutes=15 * i),
        open=close,
        high=high,
        low=low,
        close=close,
        volume=volume,
    )


def test_volume_profile_poc_and_value_area():
    bars = [
        make_bar(0, 100, high=100, low=100, volume=1),
        make_bar(1, 101, high=101, low=101, volume=2),
        make_bar(2, 102, high=102, low=102, volume=10),
        make_bar(3, 103, high=103, low=103, volume=1),
    ]
    profile = build_volume_profile(bars, bin_size=1.0, value_area_pct=0.70)
    assert profile is not None
    assert profile.total_volume == 14
    assert 102 <= profile.poc <= 103
    assert profile.val <= profile.vah
    assert profile.low == 100 and profile.high == 103


def test_pbd_detector_detects_p_shape():
    bars = [make_bar(i, 100.0, high=100.5, low=99.5, volume=10) for i in range(4)]
    # impulse up
    for i, close in enumerate((101.5, 103.0, 104.5), start=4):
        bars.append(make_bar(i, close, high=close + 0.5, low=close - 0.5, volume=20))
    # consolidation: one low-volume low bar, then heavy volume at the upper end
    bars.append(make_bar(7, 104.3, high=104.4, low=104.2, volume=1))
    for i in range(1, 8):
        bars.append(make_bar(7 + i, 104.9, high=105.0, low=104.8, volume=100))
    detector = PBDBoxDetector(box_bars=8, impulse_bars=3, impulse_atr=1.5, box_max_atr=1.5)
    box = detector.update(bars, atr=1.0)
    assert box is not None
    assert box.kind == "P"
    assert box.high == pytest.approx(105.0)
    assert box.low == pytest.approx(104.2)


def test_pbd_strategy_generates_breakout_retest_signal():
    bars = [make_bar(i, 100.0, high=100.5, low=99.5, volume=10) for i in range(40)]
    for i, close in enumerate((101.5, 103.0, 104.5), start=40):
        bars.append(make_bar(i, close, high=close + 0.5, low=close - 0.5, volume=20))
    bars.append(make_bar(43, 104.3, high=104.4, low=104.2, volume=1))
    for i in range(1, 8):
        bars.append(make_bar(43 + i, 104.9, high=105.0, low=104.8, volume=100))
    # breakout bar closes above box high
    bars.append(make_bar(51, 105.6, high=105.8, low=104.8, volume=200))
    # retest bar: touches 105.0 and closes back above
    bars.append(make_bar(52, 105.3, high=105.5, low=104.9, volume=150))

    strategy = create_strategy("pbd_inspired", {"entry_mode": "breakout_retest", "min_bars": 40, "weekly_filter_mode": "off"})
    signal = None
    for bar in bars:
        signal = strategy.on_bar(bar, None)
        if signal is not None:
            break

    assert signal is not None
    assert signal.action == "buy"
    assert signal.stop_distance and signal.stop_distance > 0
    assert signal.take_profit_distance == pytest.approx(signal.stop_distance * 1.5)


def test_pbd_registry_and_grid():
    names = list_strategies()
    assert "pbd_inspired" in names
    grid = strategy_grids()["pbd_inspired"]
    assert "box_bars" in grid and "impulse_atr" in grid
