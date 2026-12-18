import json

import pytest

from scripts import monitor_spread as monitor


@pytest.fixture
def paper_paths(tmp_path, monkeypatch):
    pos = tmp_path / "position.json"
    pending = tmp_path / "position.pending.json"
    monkeypatch.setattr(monitor, "POSITION", pos)
    monkeypatch.setattr(monitor, "PENDING_POSITION", pending)
    return pos, pending


@pytest.mark.parametrize("position_written", [False, True])
def test_interrupted_transition_blocks_retry_and_restart(paper_paths, position_written):
    _, pending = paper_paths
    before = {"state": "long", "entry": {"spread": .1}}
    after = {"state": "flat", "entry": before["entry"], "exit": {"spread": .2}}
    monitor.save_position(before)
    with pytest.raises(OSError, match="simulated interruption"):
        with monitor.paper_transition(before, after):
            if position_written:
                monitor.save_position(after)
            raise OSError("simulated interruption")

    assert json.loads(pending.read_text(encoding="utf-8")) == {"before": before, "after": after}
    with pytest.raises(RuntimeError, match="reconcile"):
        monitor.load_position()
    with pytest.raises(RuntimeError, match="reconcile"):
        monitor.require_no_pending_position()


def test_committed_transition_clears_marker(paper_paths):
    _, pending = paper_paths
    before = monitor.load_position()
    after = {"state": "short", "entry": {"spread": .3}}
    with monitor.paper_transition(before, after):
        monitor.save_position(after)
    assert not pending.exists()
    assert monitor.load_position() == after


def test_monitor_writer_excludes_duplicate_writer(tmp_path):
    path = tmp_path / "position.lock"
    with monitor.paper_writer_lock(path):
        with pytest.raises(RuntimeError, match="writer lock"):
            with monitor.paper_writer_lock(path):
                pytest.fail("duplicate writer entered")
    with monitor.paper_writer_lock(path):
        pass


def test_corrupt_position_does_not_default_to_flat(paper_paths):
    pos, _ = paper_paths
    pos.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError):
        monitor.load_position()
