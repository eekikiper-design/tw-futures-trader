import json

import pytest

from tw_futures.runner import RunnerLock, RunnerLockError, read_lock, retry_call


def test_runner_lock_blocks_second_instance(tmp_path):
    path = tmp_path / "runner.lock"
    with RunnerLock(path, mode="paper"):
        assert path.exists()
        assert read_lock(path)["mode"] == "paper"
        with pytest.raises(RunnerLockError):
            RunnerLock(path).acquire()
    assert not path.exists()


def test_runner_lock_clears_stale_lock(tmp_path):
    path = tmp_path / "runner.lock"
    path.write_text(json.dumps({"pid": 99999999, "mode": "paper"}), encoding="utf-8")
    with RunnerLock(path, mode="live"):
        assert read_lock(path)["pid"] != 99999999
    assert not path.exists()


def test_retry_call_retries_until_success():
    attempts = {"count": 0}

    def flaky():
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise RuntimeError("temporary")
        return "ok"

    assert retry_call(flaky, attempts=3, delay_seconds=0) == "ok"
    assert attempts["count"] == 3


def test_retry_call_raises_after_attempts():
    def always_fail():
        raise RuntimeError("nope")

    with pytest.raises(RuntimeError, match="nope"):
        retry_call(always_fail, attempts=2, delay_seconds=0)
