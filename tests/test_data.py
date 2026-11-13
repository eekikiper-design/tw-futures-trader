from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from tw_futures.constants import TAIPEI
from tw_futures.data.aggregator import BarAggregator
from tw_futures.data.base import filter_session, normalize_bars, resample_bars
from tw_futures.data.synthetic import SyntheticFeed

from conftest import bars_frame, make_config


def test_resample_bars_ohlcv():
    rows = [
        {"ts": "2026-01-05 08:46", "open": 100, "high": 101, "low": 99, "close": 100.5, "volume": 10},
        {"ts": "2026-01-05 08:47", "open": 100.5, "high": 102, "low": 100, "close": 101.5, "volume": 20},
        {"ts": "2026-01-05 08:48", "open": 101.5, "high": 102.5, "low": 101, "close": 102, "volume": 30},
        {"ts": "2026-01-05 08:49", "open": 102, "high": 103, "low": 101.5, "close": 102.5, "volume": 40},
        {"ts": "2026-01-05 08:50", "open": 102.5, "high": 104, "low": 102, "close": 103, "volume": 50},
        {"ts": "2026-01-05 08:51", "open": 103, "high": 103.5, "low": 102.5, "close": 103.2, "volume": 60},
    ]
    frame = bars_frame(rows)
    out = resample_bars(frame, 5)
    assert len(out) == 2
    first = out.iloc[0]
    assert first["open"] == 100
    assert first["high"] == 104
    assert first["low"] == 99
    assert first["close"] == 103
    assert first["volume"] == 150
    assert out.index[0] == pd.Timestamp("2026-01-05 08:50", tz=TAIPEI)


def test_normalize_and_filter_session():
    frame = pd.DataFrame(
        {
            "ts": ["2026-01-05 08:40", "2026-01-05 08:46", "2026-01-05 13:46"],
            "open": [1, 2, 3],
            "high": [1, 2, 3],
            "low": [1, 2, 3],
            "close": [1, 2, 3],
            "volume": [1, 1, 1],
        }
    )
    normalized = normalize_bars(frame)
    assert str(normalized.index.tz) == "Asia/Taipei"
    filtered = filter_session(normalized)
    assert len(filtered) == 1
    assert filtered.index[0].hour == 8


def test_bar_aggregator_buckets_and_flush():
    agg = BarAggregator(5)
    tz = TAIPEI
    assert agg.add("2330", datetime(2026, 1, 5, 8, 46, tzinfo=tz), 100, 1) == []
    agg.add("2330", datetime(2026, 1, 5, 8, 48, tzinfo=tz), 102, 2)
    agg.add("2330", datetime(2026, 1, 5, 8, 50, tzinfo=tz), 101, 3)
    # 跨到下一根（08:50:01 屬於 08:55）時，才會完成 08:50 這根
    bars = agg.add("2330", datetime(2026, 1, 5, 8, 50, 1, tzinfo=tz), 103, 4)
    assert len(bars) == 1
    bar = bars[0]
    assert bar.ts == datetime(2026, 1, 5, 8, 50, tzinfo=tz)
    assert (bar.open, bar.high, bar.low, bar.close) == (100, 102, 100, 101)
    assert bar.volume == 6
    flushed = agg.flush("2330")
    assert len(flushed) == 1 and flushed[0].close == 103


def test_synthetic_feed_is_deterministic_and_session_bounded():
    cfg = make_config()
    feed = SyntheticFeed(cfg)
    spec = cfg.primary_symbol
    from tw_futures.contracts import ContractSpec

    contract = ContractSpec.from_symbol_config(spec)
    from datetime import date

    start, end = date(2026, 1, 5), date(2026, 1, 9)
    first = feed.load(contract, start, end)
    second = feed.load(contract, start, end)
    pd.testing.assert_frame_equal(first, second)
    assert len(first) == 5 * 300
    assert first.index[0].time() == datetime(2026, 1, 5, 8, 46).time()
    assert (first["high"] >= first[["open", "close"]].max(axis=1)).all()
    assert (first["low"] <= first[["open", "close"]].min(axis=1)).all()
