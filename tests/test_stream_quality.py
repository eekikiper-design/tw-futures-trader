from datetime import datetime, time
from types import SimpleNamespace

from tw_futures.constants import TAIPEI
from tw_futures.stream_quality import StreamQualityMonitor


def monitor(**kwargs):
    return StreamQualityMonitor(
        bar_interval_min=5,
        session_start=time(8, 45),
        session_end=time(13, 45),
        **kwargs,
    )


def tick(ts, price=100.0):
    return SimpleNamespace(symbol="2330", ts=ts, price=price)


def bar(ts, close=100.0, high=101.0, low=99.0, open_=100.0):
    return SimpleNamespace(
        symbol="2330", ts=ts, open=open_, high=high, low=low, close=close
    )


def test_stream_quality_stale_and_critical():
    m = monitor(tick_stale_sec=15, halt_after_sec=30)
    ts = datetime(2026, 1, 5, 9, 0, tzinfo=TAIPEI)
    m.on_tick(tick(ts), now=ts)
    assert m.snapshot(now=ts)["status"] == "ok"

    later = datetime(2026, 1, 5, 9, 0, 20, tzinfo=TAIPEI)
    assert m.snapshot(now=later)["status"] == "stale"
    assert m.snapshot(now=later)["critical"] is False

    too_late = datetime(2026, 1, 5, 9, 0, 31, tzinfo=TAIPEI)
    snapshot = m.snapshot(now=too_late)
    assert snapshot["status"] == "critical"
    assert snapshot["critical"] is True


def test_stream_quality_detects_gap_duplicate_and_invalid():
    m = monitor(max_gaps=0, max_duplicates=0, tick_stale_sec=999, halt_after_sec=9999)
    t0 = datetime(2026, 1, 5, 9, 0, tzinfo=TAIPEI)
    m.on_tick(tick(t0), now=t0)
    m.on_bar(bar(t0), now=t0)
    # gap: 09:00 -> 09:15
    m.on_bar(bar(datetime(2026, 1, 5, 9, 15, tzinfo=TAIPEI)), now=datetime(2026, 1, 5, 9, 15, tzinfo=TAIPEI))
    # duplicate timestamp
    m.on_bar(bar(datetime(2026, 1, 5, 9, 15, tzinfo=TAIPEI)), now=datetime(2026, 1, 5, 9, 16, tzinfo=TAIPEI))
    # invalid OHLC
    now = datetime(2026, 1, 5, 9, 20, tzinfo=TAIPEI)
    m.on_tick(tick(now), now=now)
    m.on_bar(bar(now, high=90, low=100), now=now)
    state = m.snapshot(now=now)["symbols"][0]
    assert state["gaps"] >= 1
    assert state["duplicates"] >= 1
    assert state["invalid"] >= 1
    assert state["status"] == "degraded"


def test_stream_quality_closed_outside_session():
    m = monitor()
    ts = datetime(2026, 1, 5, 9, 0, tzinfo=TAIPEI)
    m.on_tick(tick(ts), now=ts)
    closed = datetime(2026, 1, 5, 15, 0, tzinfo=TAIPEI)
    snapshot = m.snapshot(now=closed)
    assert snapshot["status"] == "closed"
    assert snapshot["critical"] is False
