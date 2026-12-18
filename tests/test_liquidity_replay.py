from datetime import date, datetime, timedelta
import json
from math import log
import sys

import pytest

from tw_futures.monitor.executable import BASELINE_METHOD, Book, Contract, TAIPEI
from tw_futures.monitor.liquidity_replay import Calendar, Frame, Window, replay


def stamp(d, hour=9, minute=0, second=0):
    return datetime(d.year, d.month, d.day, hour, minute, second, tzinfo=TAIPEI)


def fixture(near_expiry=date(2027, 1, 20), *, near_txf=1, next_txf=3, missing_on_exit=False):
    start = date(2027, 1, 6)
    through = date(2027, 2, 27)
    weekdays = [start + timedelta(days=k) for k in range((through - start).days + 1)
                if (start + timedelta(days=k)).weekday() < 5]
    calendar = Calendar(through, tuple(Window(d, stamp(d), stamp(d, 13, 30)) for d in weekdays))
    contracts = (
        Contract("TXF", "TXFA7", "202701", stamp(near_expiry, 13, 30)),
        Contract("TXF", "TXFB7", "202702", stamp(date(2027, 2, 17), 13, 30)),
        Contract("MTWN", "MTWN.2701", "202701", stamp(date(2027, 1, 28), 13, 50)),
        Contract("MTWN", "MTWN.2702", "202702", stamp(date(2027, 2, 25), 13, 50)),
    )
    cur = log(39000.5) - log(3300.125) - .25 * log(33)
    stats = dict(asof="2027-01-05", method=BASELINE_METHOD, sample_count=10, mean=cur + .001, std=.0003)
    baselines = {"TXFA7/MTWN.2701": stats, "TXFB7/MTWN.2702": stats}
    times = [stamp(start, second=i) for i in (0, 10, 20)]
    exit_start = stamp(weekdays[5])
    times.extend((exit_start, exit_start + timedelta(seconds=10)))
    frames = []
    for ts in times:
        books = {
            "TXFA7": Book(ts, 39000, 39001, near_txf, near_txf),
            "TXFB7": Book(ts, 39000, 39001, next_txf, next_txf),
            "MTWN.2701": Book(ts, 3300, 3300.25, 54, 54),
            "MTWN.2702": Book(ts, 3300, 3300.25, 36, 36),
        }
        if missing_on_exit and ts == exit_start:
            books["MTWN.2701"] = Book(ts, 3300, 3300.25, 54, 0)
            books["MTWN.2702"] = Book(ts, 3300, 3300.25, 36, 0)
        frames.append(Frame(ts, contracts, books, baselines, 33))
    return frames, calendar


def test_liquidity_priority_ranks_by_weakest_leg_and_exits_on_original_pair():
    frames, calendar = fixture()
    result = replay(frames, calendar, min_days=7)
    trade, = result["trades"]
    assert trade["pair"] == ["TXFB7", "MTWN.2702"]  # 2x weak leg beats 1x, despite greater near MTWN depth
    assert trade["exit"] == "time_exit"
    assert trade["closed_at"] == trade["exit_from"]


def test_seven_vs_ten_excludes_partial_current_and_expiry_days():
    frames, calendar = fixture(near_txf=4, next_txf=1)
    near, = replay(frames, calendar, min_days=7)["trades"]
    nxt, = replay(frames, calendar, min_days=10)["trades"]
    assert near["full_days_left"] == 9
    assert near["pair"][0] == "TXFA7" and nxt["pair"][0] == "TXFB7"


def test_timed_exit_does_not_simulate_a_fill_with_insufficient_exit_depth():
    frames, calendar = fixture(missing_on_exit=True)
    result = replay(frames, calendar, min_days=7)
    assert result["counts"]["timed_exit_unfilled_frames"] == 1
    assert result["trades"][0]["closed_at"] == frames[-1].now.isoformat()
    assert result["trades"][0]["exit_waited"]
    still_open = replay(frames[:-1], calendar, min_days=7)
    assert still_open["open_at_end"] and still_open["trades"][0]["closed_at"] is None


def test_expiry_without_exit_is_reported_not_booked_as_a_trade_close():
    frames, calendar = fixture(near_txf=4, next_txf=1)
    expiry = frames[0].contracts[0].expiry
    missed = Frame(expiry + timedelta(seconds=10), frames[0].contracts, {}, {}, 33)
    result = replay([*frames[:3], missed], calendar, min_days=7)
    assert result["counts"]["held_past_expiry"] == 1
    assert result["trades"][0]["missed_expiry"] and result["open_at_end"]


def test_same_book_repoll_does_not_prove_liquidity_and_uncovered_calendar_fails_closed():
    frames, calendar = fixture()
    first = frames[0]
    repeated = [Frame(f.now, f.contracts, first.books, f.baselines, f.fx) for f in frames]
    assert not replay(repeated, calendar, min_days=7)["trades"]
    short = Calendar(date(2027, 1, 19), tuple(w for w in calendar.windows if w.trading_day.day <= 19 and w.trading_day.month == 1))
    assert not replay(frames, short, min_days=7)["trades"]


def test_splits_and_night_session_use_trading_day_not_number_of_windows():
    frames, calendar = fixture()
    current = calendar.windows[0]
    following = calendar.windows[1]
    previous_night = Window(following.trading_day, current.end + timedelta(hours=2), following.start - timedelta(hours=4))
    with_night = Calendar(calendar.through, (current, previous_night, *calendar.windows[1:]))
    expiry = frames[0].contracts[0].expiry
    assert len(with_night.full_days_before(current, expiry)) == 9
    assert with_night.full_days_before(current, expiry)[0] == previous_night.start


def test_cli_compares_both_replay_cases_from_local_frames(tmp_path, monkeypatch, capsys):
    from scripts.replay_spread_liquidity import main

    frames, calendar = fixture(near_txf=4, next_txf=1)
    capture = tmp_path / "capture.jsonl"
    session = tmp_path / "sessions.json"
    rows = []
    for f in frames:
        legs = {"TXF": [], "MTWN": []}
        for c in f.contracts:
            b = f.books[c.code]
            legs[c.root].append({"code": c.code, "month": c.month, "expiry": c.expiry.isoformat(),
                                 "depth": {**vars(b), "ts": b.ts.isoformat()}})
        rows.append(json.dumps({"ts": f.now.isoformat(), "txf_source": "taifex_exchange_depth", "txf": legs["TXF"],
                                "mtwn": {"schema_version": 1, "source": "sgx_mdc_exchange_depth",
                                         "published_at": f.now.isoformat(), "contracts": legs["MTWN"]},
                                "baselines": f.baselines, "fx_asof": f.now.date().isoformat(), "fx": f.fx}))
    capture.write_text("\n".join(rows), encoding="utf-8")
    session.write_text(json.dumps({"through": calendar.through.isoformat(), "windows": [
        {k: v.isoformat() for k, v in vars(w).items()} for w in calendar.windows]}), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["replay", str(capture), str(session)])
    assert main() == 0
    scenarios = json.loads(capsys.readouterr().out)["scenarios"]
    assert [case["trades"][0]["pair"][0] for case in scenarios] == ["TXFB7", "TXFA7"]

    capture.write_text("time,open,high,low,close,volume\n0,1,1,1,1,0", encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2
    assert "cannot run historical replay" in capsys.readouterr().err
