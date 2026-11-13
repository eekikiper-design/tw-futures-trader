from datetime import datetime, timedelta

import pytest

from tw_futures.constants import TAIPEI
from tw_futures.features import ATRProvider, BollingerProvider, FeatureStore, MarketView
from tw_futures.models import Bar
from tw_futures.strategy import create_strategy
from tw_futures.strategy.indicators import ATR, SMA, RollingStd


def make_bars(count=120):
    bars = []
    price = 100.0
    for i in range(count):
        price += 0.2 + (0.4 if i % 7 == 0 else -0.15)
        high = price + 0.8
        low = price - 0.8
        bars.append(
            Bar(
                "2330",
                datetime(2026, 1, 5, 9, 0, tzinfo=TAIPEI) + timedelta(minutes=5 * i),
                price,
                high,
                low,
                price,
                100.0,
            )
        )
    return bars


def test_atr_provider_matches_indicator():
    bars = make_bars(30)
    provider = ATRProvider(14)
    indicator = ATR(14)
    for bar in bars:
        provider.update(bar)
        expected = indicator.update(bar.high, bar.low, bar.close)
    assert provider.get("2330") == pytest.approx(expected)


def test_feature_store_and_view_reset():
    bars = make_bars(30)
    store = FeatureStore([ATRProvider(14)])
    for bar in bars:
        store.update_bar(bar)
    view = MarketView(store)
    assert view.has("atr")
    assert view.atr("2330") is not None
    assert store.describe() == {"atr": "ATRProvider"}
    store.reset()
    assert view.atr("2330") is None


def test_ma_cross_view_matches_internal_atr():
    bars = make_bars(120)
    without_view = create_strategy("ma_cross", {})
    with_view = create_strategy("ma_cross", {})
    store = FeatureStore.from_strategy(with_view)
    with_view.set_view(MarketView(store))

    signals_without = []
    signals_with = []
    for bar in bars:
        signals_without.append(without_view.on_bar(bar, None))
        store.update_bar(bar)
        signals_with.append(with_view.on_bar(bar, None))

    assert len(signals_without) == len(signals_with)
    for left, right in zip(signals_without, signals_with):
        if left is None:
            assert right is None
            continue
        assert right is not None
        assert left.action == right.action
        assert left.stop_distance == pytest.approx(right.stop_distance)
        assert left.take_profit_distance == pytest.approx(right.take_profit_distance)


def test_bollinger_provider_matches_indicators():
    bars = make_bars(40)
    provider = BollingerProvider(20, 2.0)
    sma = SMA(20)
    std = RollingStd(20)
    for bar in bars:
        provider.update(bar)
        mid = sma.update(bar.close)
        deviation = std.update(bar.close)
    bands = provider.get("2330")
    assert bands is not None
    assert bands.mid == pytest.approx(mid)
    assert bands.std == pytest.approx(deviation)
    assert bands.upper == pytest.approx(mid + 2.0 * deviation)
    assert bands.lower == pytest.approx(mid - 2.0 * deviation)


def test_feature_store_builds_bollinger_for_mean_reversion():
    strategy = create_strategy("mean_reversion", {})
    store = FeatureStore.from_strategy(strategy)
    assert store.describe() == {"atr": "ATRProvider", "bollinger": "BollingerProvider"}


def test_mean_reversion_view_matches_internal_indicators():
    bars = make_bars(140)
    without_view = create_strategy("mean_reversion", {})
    with_view = create_strategy("mean_reversion", {})
    store = FeatureStore.from_strategy(with_view)
    with_view.set_view(MarketView(store))

    signals_without = []
    signals_with = []
    for bar in bars:
        signals_without.append(without_view.on_bar(bar, None))
        store.update_bar(bar)
        signals_with.append(with_view.on_bar(bar, None))

    assert len(signals_without) == len(signals_with)
    for left, right in zip(signals_without, signals_with):
        if left is None:
            assert right is None
            continue
        assert right is not None
        assert left.action == right.action
        assert left.stop_distance == pytest.approx(right.stop_distance)
        if left.take_profit_distance is None:
            assert right.take_profit_distance is None
        else:
            assert right.take_profit_distance == pytest.approx(left.take_profit_distance)


def test_feature_freshness_warmup_ok_and_stale():
    bars = make_bars(30)
    store = FeatureStore([ATRProvider(14)])
    now = datetime(2026, 1, 5, 9, 0, tzinfo=TAIPEI)
    store.update_bar(bars[0], now=now)
    state = store.freshness("2330", now=now, max_age_sec=30)
    assert state["status"] == "warming_up"
    assert state["critical"] is False

    for bar in bars[1:]:
        store.update_bar(bar, now=now)
    state = store.freshness("2330", now=now, max_age_sec=30)
    assert state["status"] == "ok"

    stale = store.freshness("2330", now=now + timedelta(seconds=60), max_age_sec=30)
    assert stale["status"] == "stale"
    assert stale["critical"] is True


class BrokenProvider:
    name = "broken"

    def update(self, bar):
        raise RuntimeError("boom")

    def get(self, symbol):
        return None

    def reset(self):
        return None


def test_feature_freshness_reports_provider_error():
    bars = make_bars(1)
    store = FeatureStore([BrokenProvider()])
    store.update_bar(bars[0])
    state = store.freshness("2330")
    assert state["status"] == "error"
    assert state["critical"] is True
    assert "boom" in state["features"]["broken"]["error"]
