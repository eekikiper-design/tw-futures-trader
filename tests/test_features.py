from datetime import datetime, timedelta

import pytest

from tw_futures.constants import TAIPEI
from tw_futures.features import (
    ATRProvider,
    BollingerProvider,
    FeatureStore,
    MarketView,
    OpeningRangeProvider,
    PriorDayVAProvider,
    WeeklyVPProvider,
)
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


def make_day_bars(day, count=60, base=100.0):
    bars = []
    for i in range(count):
        price = base + (i % 11) * 0.4
        bars.append(
            Bar(
                "2330",
                datetime(2026, 1, day, 8, 45, tzinfo=TAIPEI) + timedelta(minutes=5 * i),
                price,
                price + 0.5,
                price - 0.5,
                price,
                100.0,
            )
        )
    return bars


def test_prior_day_va_provider_builds_previous_day():
    provider = PriorDayVAProvider(min_prior_bars=20)
    prior = make_day_bars(5)
    for bar in prior:
        provider.update(bar)
    assert provider.get("2330") is None
    provider.update(make_day_bars(6, count=1)[0])
    value = provider.get("2330")
    assert value is not None
    assert value.day == prior[0].ts.date()
    assert value.val <= value.vah
    assert value.bars == 60


def test_feature_store_builds_prior_day_va_for_mp80():
    strategy = create_strategy("market_profile_80", {})
    store = FeatureStore.from_strategy(strategy)
    assert "prior_day_va" in store.describe()
    assert "atr" in store.describe()


def test_market_profile_80_view_matches_internal_profile():
    prior = make_day_bars(5)
    next_day = [
        Bar("2330", datetime(2026, 1, 6, 8, 50, tzinfo=TAIPEI), 110.0, 110.0, 109.0, 109.5, 100.0),
        Bar("2330", datetime(2026, 1, 6, 8, 55, tzinfo=TAIPEI), 109.5, 110.0, 108.0, 108.5, 100.0),
        Bar("2330", datetime(2026, 1, 6, 9, 0, tzinfo=TAIPEI), 108.5, 109.0, 103.0, 103.5, 100.0),
    ]
    for minutes in range(9 * 60 + 5, 10 * 60 + 20, 5):
        hh, mm = divmod(minutes, 60)
        next_day.append(
            Bar("2330", datetime(2026, 1, 6, hh, mm, tzinfo=TAIPEI), 101.0, 101.5, 100.5, 101.0, 100.0)
        )

    without_view = create_strategy("market_profile_80", {})
    with_view = create_strategy("market_profile_80", {})
    store = FeatureStore.from_strategy(with_view)
    with_view.set_view(MarketView(store))

    signals_without = []
    signals_with = []
    for bar in prior + next_day:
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


def test_weekly_vp_provider_builds_previous_week():
    provider = WeeklyVPProvider(min_week_bars=20)
    week1 = make_day_bars(5, count=60)
    for bar in week1:
        provider.update(bar)
    assert provider.get("2330") is None
    next_week = Bar(
        "2330",
        datetime(2026, 1, 12, 8, 50, tzinfo=TAIPEI),
        100.0,
        101.0,
        99.0,
        100.0,
        100.0,
    )
    provider.update(next_week)
    profile = provider.get("2330")
    assert profile is not None
    assert profile.val <= profile.vah
    assert profile.poc > 0


def test_feature_store_builds_weekly_vp_for_pbd():
    strategy = create_strategy("pbd_inspired", {})
    store = FeatureStore.from_strategy(strategy)
    assert "weekly_vp" in store.describe()
    assert "atr" in store.describe()


def test_opening_range_provider_waits_until_or_end():
    provider = OpeningRangeProvider(or_minutes=30)
    for hh, mm in ((8, 50), (8, 55), (9, 0), (9, 5), (9, 10)):
        provider.update(
            Bar("2330", datetime(2026, 1, 5, hh, mm, tzinfo=TAIPEI), 101, 102, 100, 101, 100)
        )
    assert provider.get("2330") is None
    provider.update(
        Bar("2330", datetime(2026, 1, 5, 9, 15, tzinfo=TAIPEI), 103, 103.5, 102.5, 103, 100)
    )
    value = provider.get("2330")
    assert value is not None
    assert value.high == 102.0
    assert value.low == 100.0
    assert value.width == 2.0
    assert value.bars == 5


def test_feature_store_builds_opening_range_for_orb():
    strategy = create_strategy("opening_range_breakout", {})
    store = FeatureStore.from_strategy(strategy)
    assert "opening_range" in store.describe()


def _orb_bars():
    bars = []
    for hh, mm in ((8, 50), (8, 55), (9, 0), (9, 5), (9, 10)):
        bars.append(Bar("2330", datetime(2026, 1, 5, hh, mm, tzinfo=TAIPEI), 101, 102, 100, 101, 100))
    bars.append(Bar("2330", datetime(2026, 1, 5, 9, 15, tzinfo=TAIPEI), 103, 103.5, 102.5, 103, 100))
    return bars


def test_opening_range_breakout_view_parity():
    without_view = create_strategy("opening_range_breakout", {})
    with_view = create_strategy("opening_range_breakout", {})
    store = FeatureStore.from_strategy(with_view)
    with_view.set_view(MarketView(store))

    signals_without = []
    signals_with = []
    for bar in _orb_bars():
        signals_without.append(without_view.on_bar(bar, None))
        store.update_bar(bar)
        signals_with.append(with_view.on_bar(bar, None))

    assert signals_without[-1] is not None
    assert signals_with[-1] is not None
    assert signals_without[-1].action == signals_with[-1].action
    assert signals_without[-1].stop_distance == pytest.approx(signals_with[-1].stop_distance)


def test_range_reversal_view_parity():
    prior = [Bar("2330", datetime(2026, 1, 5, 9, 0, tzinfo=TAIPEI), 100, 105, 95, 100, 100)]
    next_bars = []
    for hh, mm in ((8, 50), (8, 55), (9, 0), (9, 5), (9, 10)):
        next_bars.append(Bar("2330", datetime(2026, 1, 6, hh, mm, tzinfo=TAIPEI), 100, 101, 99, 100, 100))
    next_bars.append(Bar("2330", datetime(2026, 1, 6, 9, 15, tzinfo=TAIPEI), 106, 106, 104, 106, 100))
    next_bars.append(Bar("2330", datetime(2026, 1, 6, 9, 20, tzinfo=TAIPEI), 104, 106, 103, 104, 100))

    config = {"max_or_atr": 10.0, "max_breakout_bars": 1}
    without_view = create_strategy("range_reversal", config)
    with_view = create_strategy("range_reversal", config)
    store = FeatureStore.from_strategy(with_view)
    with_view.set_view(MarketView(store))

    signals_without = []
    signals_with = []
    for bar in prior + next_bars:
        signals_without.append(without_view.on_bar(bar, None))
        store.update_bar(bar)
        signals_with.append(with_view.on_bar(bar, None))

    assert signals_without[-1] is not None
    assert signals_with[-1] is not None
    assert signals_without[-1].action == signals_with[-1].action
    assert signals_without[-1].stop_distance == pytest.approx(signals_with[-1].stop_distance)


def test_rsi_provider_range_and_monotonic():
    from tw_futures.features import RSIProvider

    bars = make_bars(40)
    provider = RSIProvider(14)
    for bar in bars:
        provider.update(bar)
    value = provider.get("2330")
    assert value is not None
    assert 0 <= value <= 100

    rising = [
        Bar("2330", bars[0].ts + timedelta(minutes=5 * i), 100 + i, 101 + i, 99 + i, 100 + i, 100)
        for i in range(20)
    ]
    provider = RSIProvider(5)
    for bar in rising:
        provider.update(bar)
    assert provider.get("2330") == pytest.approx(100.0)


def test_kd_provider_range():
    from tw_futures.features import KDProvider

    provider = KDProvider(9, 3)
    for bar in make_bars(40):
        provider.update(bar)
    value = provider.get("2330")
    assert value is not None
    assert 0 <= value.k <= 100
    assert 0 <= value.d <= 100


def test_macd_provider_histogram_identity():
    from tw_futures.features import MACDProvider

    provider = MACDProvider(3, 5, 2)
    for bar in make_bars(40):
        provider.update(bar)
    value = provider.get("2330")
    assert value is not None
    assert value.histogram == pytest.approx(value.macd - value.signal)


def test_feature_store_from_config_builds_momentum_features():
    store = FeatureStore.from_config(
        {
            "rsi": {"period": 5},
            "kd": {"period": 3, "smooth": 2},
            "macd": {"fast": 3, "slow": 5, "signal": 2},
        }
    )
    for bar in make_bars(40):
        store.update_bar(bar)
    view = MarketView(store)
    assert view.rsi("2330") is not None
    assert view.kd("2330") is not None
    assert view.macd("2330") is not None
    assert store.describe() == {"rsi": "RSIProvider", "kd": "KDProvider", "macd": "MACDProvider"}
