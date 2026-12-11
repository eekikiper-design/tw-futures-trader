from datetime import datetime, timedelta

import pytest

from tw_futures.constants import TAIPEI
from tw_futures.execution.guards import KillSwitch, OrderRateLimiter, RunnerLock
from tw_futures.execution.order_limit import OrderRateLimiter as Limit


def _clock(t: float):
    """回傳可替換的 monotonic 時鐘（每次 +t 秒）。"""
    state = {"t": 0.0}

    def tick():
        state["t"] += t
        return state["t"]

    return tick


def test_allow_until_minute_cap():
    lim = Limit(per_minute=3, per_day=100)
    assert lim.allow() == (True, "ok")
    assert lim.allow() == (True, "ok")
    assert lim.allow() == (True, "ok")
    ok, reason = lim.allow()
    assert ok is False
    assert "per_minute" in reason


def test_minute_window_slides():
    lim = Limit(per_minute=2, per_day=100)
    lim._mono = _clock(0)
    assert lim.allow() == (True, "ok")
    assert lim.allow() == (True, "ok")
    assert lim.allow()[0] is False

    lim._mono = _clock(61)  # 61 秒後，第一分鐘的兩筆都過期
    assert lim.allow() == (True, "ok")


def test_day_cap_resets_on_new_day():
    lim = Limit(per_minute=100, per_day=2)
    d = datetime(2026, 12, 12, 10, 0, tzinfo=TAIPEI)
    lim._now = lambda: d
    assert lim.allow() == (True, "ok")
    assert lim.allow() == (True, "ok")
    assert lim.allow()[0] is False

    lim._now = lambda: d + timedelta(days=1)
    assert lim.allow() == (True, "ok")  # 跨日歸零


def test_stats_and_reset():
    lim = Limit(per_minute=5, per_day=10)
    lim.allow()
    assert lim.stats["minute_used"] == 1
    assert lim.stats["day_used"] == 1
    lim.reset()
    assert lim.stats["minute_used"] == 0
    assert lim.stats["day_used"] == 0


def test_guards_facade_exports(tmp_path):
    # 單一 import 點，三件都能拿到且可運作
    ks = KillSwitch(tmp_path / "KS")
    assert ks.active is False
    ks.activate("test")
    assert ks.active is True
    assert ks.reason() == "test"
    ks.deactivate()
    assert ks.active is False

    lim = OrderRateLimiter(per_minute=1, per_day=1)
    assert lim.allow()[0] is True

    with RunnerLock(tmp_path / "runner.lock", mode="paper"):
        with pytest.raises(Exception):
            RunnerLock(tmp_path / "runner.lock").acquire()
