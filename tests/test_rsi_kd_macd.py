from datetime import datetime, timedelta

import pytest

from tw_futures.constants import TAIPEI
from tw_futures.features import FeatureStore, MarketView
from tw_futures.models import Bar
from tw_futures.strategy import create_strategy, list_strategies


def trend_reversal_bars(count=140):
    bars = []
    price = 100.0
    for i in range(count):
        if i < 60:
            price -= 0.45
        elif i < 100:
            price += 0.8
        else:
            price += 0.1
        bars.append(
            Bar(
                "2330",
                datetime(2026, 1, 5, 9, 0, tzinfo=TAIPEI) + timedelta(minutes=5 * i),
                price,
                price + 0.4,
                price - 0.4,
                price,
                100.0,
            )
        )
    return bars


def test_rsi_kd_macd_registered_and_features_declared():
    assert "rsi_kd_macd" in list_strategies()
    strategy = create_strategy("rsi_kd_macd", {})
    config = strategy.feature_config()
    assert {"atr", "rsi", "kd", "macd"} <= set(config)
    store = FeatureStore.from_strategy(strategy)
    assert store.describe() == {
        "atr": "ATRProvider",
        "rsi": "RSIProvider",
        "kd": "KDProvider",
        "macd": "MACDProvider",
    }


def test_reversion_signal_and_view_parity():
    bars = trend_reversal_bars()
    without_view = create_strategy("rsi_kd_macd", {"mode": "reversion"})
    with_view = create_strategy("rsi_kd_macd", {"mode": "reversion"})
    store = FeatureStore.from_strategy(with_view)
    with_view.set_view(MarketView(store))

    signals_without = []
    signals_with = []
    for bar in bars:
        signals_without.append(without_view.on_bar(bar, None))
        store.update_bar(bar)
        signals_with.append(with_view.on_bar(bar, None))

    assert any(signal is not None for signal in signals_without)
    for left, right in zip(signals_without, signals_with):
        if left is None:
            assert right is None
            continue
        assert right is not None
        assert left.action == right.action
        assert left.stop_distance == pytest.approx(right.stop_distance)
        assert left.take_profit_distance == pytest.approx(right.take_profit_distance)


def test_reversion_requires_rsi_trigger():
    bars = trend_reversal_bars()
    # oversold=0 讓 RSI 永遠不可能觸發；即使 KD/MACD 有確認也不應進場
    strategy = create_strategy(
        "rsi_kd_macd", {"mode": "reversion", "rsi_oversold": 0.0}
    )
    signals = [strategy.on_bar(bar, None) for bar in bars]
    assert all(signal is None for signal in signals)
