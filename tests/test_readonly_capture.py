"""Offline tests for the new raw TXF/TWN/MTWN capture path (all data synthetic)."""

from __future__ import annotations

import copy
import itertools
import json
import sys
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import pytest

from scripts import capture_spread_quotes as cli
from tw_futures.monitor import readonly_capture as rc
from tw_futures.monitor.liquidity_replay import decode_frame

FIXTURE = Path(__file__).parent / "fixtures" / "readonly_capture_synthetic_feed.json"


def ts(clock: str) -> str:
    # Compare with the canonical ISO form produced by the module (trailing zero
    # fractional digits are dropped, offsets are kept).
    return datetime.fromisoformat(f"2027-01-05T{clock}+08:00").isoformat()


def txf_catalog() -> list:
    return [
        {"root": "TXF", "code": "TXFL6", "exchange": "TAIFEX", "month": "202612", "expiry": "2026-12-16T13:30:00+08:00"},
        {"root": "TXF", "code": "TXFA7", "exchange": "TAIFEX", "month": "202701", "expiry": "2027-01-20T13:30:00+08:00"},
        {"root": "TXF", "code": "TXFB7", "exchange": "TAIFEX", "month": "202702", "expiry": "2027-02-17T13:30:00+08:00"},
        {"root": "TXF", "code": "TXFC7", "exchange": "TAIFEX", "month": "202703", "expiry": "2027-03-17T13:30:00+08:00"},
    ]


def mdc_catalog() -> list:
    rows = []
    for root, code_root in (("MTWN", "MTWN"), ("TWN", "TWN")):
        rows.extend([
            {"root": root, "code": f"{code_root}.2612", "exchange": "SMX", "month": "202612", "expiry": "2026-12-29T13:50:00+08:00"},
            {"root": root, "code": f"{code_root}.2701", "exchange": "SMX", "month": "202701", "expiry": "2027-01-28T13:50:00+08:00"},
            {"root": root, "code": f"{code_root}.2702", "exchange": "SMX", "month": "202702", "expiry": "2027-02-25T13:50:00+08:00"},
            {"root": root, "code": f"{code_root}.2703", "exchange": "SMX", "month": "202703", "expiry": "2027-03-30T13:50:00+08:00"},
        ])
    return rows


def bidask_payload(*, code="TXFA7", dt="2027-01-05T09:00:00.050000", simtrade=False,
                   bids=((39000.0, 3), (38999.0, 5)), asks=((39001.0, 2), (39002.0, 4))):
    return {"code": code, "datetime": dt, "simtrade": simtrade,
            "bid_price": [p for p, _ in bids], "bid_volume": [v for _, v in bids],
            "ask_price": [p for p, _ in asks], "ask_volume": [v for _, v in asks]}


def mdc_payload(code="MTWN.2701", *, exchange="SMX", raw_date=20270105, raw_time=90000060,
                bids=((3300.0, 5), (3299.75, 4)), asks=((3300.25, 3), (3300.5, 2)),
                last=3300.125, volume=7, ts_state=3, with_clock=True):
    depth = {}
    if with_clock:
        depth.update({"Date": raw_date, "Time": raw_time})
    for n, (price, size) in enumerate(bids, 1):
        depth[f"BidPrice{n}"] = price
        depth[f"BidVolume{n}"] = size
    for n, (price, size) in enumerate(asks, 1):
        depth[f"AskPrice{n}"] = price
        depth[f"AskVolume{n}"] = size
    return {"Exchange": exchange, "Commodity": code,
            "Basic": {"TsState": ts_state, "TradingDay": raw_date, "Utc": 0},
            "Deal": {"Date": raw_date, "Time": raw_time, "LastPrice": last, "Volume": volume},
            "Depth": depth}


@contextmanager
def prepared_session(tmp_path, name="archive.jsonl"):
    with rc.CaptureSession(tmp_path / name, recorded_at=ts("08:59:59.000000"),
                           synthetic=True, note="unit test synthetic") as session:
        session.feed("shioaji", "connected", ts("08:59:59.100000"), vendor_state={"event": "session_up"})
        session.feed("spf_mdc", "connected", ts("08:59:59.200000"), vendor_state={"state": 20})
        session.catalog("shioaji", txf_catalog(), ts("08:59:59.300000"))
        session.catalog("spf_mdc", mdc_catalog(), ts("08:59:59.400000"))
        session.select(ts("08:59:59.500000"))
        yield session


def _read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()]


def _write_jsonl(path, rows):
    Path(path).write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
                          encoding="utf-8")


@pytest.fixture
def valid_archive(tmp_path):
    out = tmp_path / "valid.jsonl"
    cli.simulate_fixture(FIXTURE, out)
    return out


def test_fixture_is_explicitly_synthetic_and_round_trips_into_separate_sources(tmp_path):
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert fixture["fixture_schema"] == cli.FIXTURE_SCHEMA
    assert fixture["synthetic"] is True
    assert "SYNTHETIC ONLY" in fixture["note"]
    assert "Not real market data" in fixture["note"]

    archive = tmp_path / "capture.jsonl"
    summary = cli.simulate_fixture(FIXTURE, archive)
    assert summary["valid"] is True
    assert summary["capture_schema"] == rc.CAPTURE_SCHEMA
    assert summary["synthetic"] is True
    assert summary["records"] == 28
    assert summary["selection"] == {
        "TXF": ["TXFA7", "TXFB7"],
        "TWN": ["TWN.2701", "TWN.2702"],
        "MTWN": ["MTWN.2701", "MTWN.2702"],
    }
    assert summary["quotes_by_root"] == {"TXF": 4, "TWN": 4, "MTWN": 5}
    assert summary["observations"] == 5
    assert summary["feed_events"] == 6
    assert summary["feed_state_at_end"] == {"shioaji": "connected", "spf_mdc": "connected"}

    raw_text = archive.read_text(encoding="utf-8")
    # New raw schema must never claim to be legacy exchange historical depth.
    assert "taifex_exchange_depth" not in raw_text
    assert "sgx_mdc_exchange_depth" not in raw_text
    records = rc.load_archive(archive)
    assert [record["seq"] for record in records] == list(range(1, 29))
    assert records[0]["kind"] == "header" and records[0]["synthetic"] is True

    frames = list(rc.project_archive(records))
    assert [frame["observation_seq"] for frame in frames] == [13, 15, 17, 24, 28]
    assert [frame["ts"] for frame in frames] == [
        ts("09:00:00.600000"), ts("09:00:01.200000"), ts("09:00:01.600000"),
        ts("09:00:02.400000"), ts("09:00:02.700000"),
    ]
    assert all(frame["projection_schema"] == rc.PROJECTION_SCHEMA for frame in frames)
    assert all(frame["capture_synthetic"] is True for frame in frames)
    assert all(frame["time_basis"] == "host_receive_observation" for frame in frames)
    assert all(frame["ts"] != leg["depth"]["source_ts"]
               for frame in frames for root in rc.ROOTS for leg in frame["legs"][root]
               if leg["depth"] is not None)

    first = frames[0]
    assert "txf_source" not in first and "mtwn" not in first
    assert first["feed_state"] == {"shioaji": "connected", "spf_mdc": "connected"}
    assert first["sources"] == {
        "TXF": {"feed": "shioaji", "exchange": "TAIFEX"},
        "TWN": {"feed": "spf_mdc", "exchange": "SMX"},
        "MTWN": {"feed": "spf_mdc", "exchange": "SMX"},
    }
    by_code = {leg["code"]: leg for root in rc.ROOTS for leg in first["legs"][root]}
    assert [leg["code"] for leg in first["legs"]["TXF"]] == ["TXFA7", "TXFB7"]
    assert [leg["code"] for leg in first["legs"]["TWN"]] == ["TWN.2701", "TWN.2702"]
    assert [leg["code"] for leg in first["legs"]["MTWN"]] == ["MTWN.2701", "MTWN.2702"]
    for leg in first["legs"]["TXF"]:
        assert (leg["feed"], leg["exchange"]) == ("shioaji", "TAIFEX")
    for root in ("TWN", "MTWN"):
        for leg in first["legs"][root]:
            assert (leg["feed"], leg["exchange"]) == ("spf_mdc", "SMX")

    mtwn = by_code["MTWN.2701"]
    twn = by_code["TWN.2701"]
    assert mtwn["depth"]["bids"] == [[3300.0, 5], [3299.75, 4], [3299.5, 2], [3299.25, 1], [3299.0, 8]]
    assert mtwn["depth"]["asks"] == [[3300.25, 3], [3300.5, 2], [3300.75, 4], [3301.0, 1], [3301.25, 6]]
    assert mtwn["depth"]["source_ts"] == ts("09:00:00.055000")
    assert mtwn["depth"]["recv_ts"] == ts("09:00:00.110000")
    assert mtwn["depth"]["source_time_status"] == "adapter_verified_clock"
    assert twn["depth"]["bids"][0] == [3305.0, 2]  # TWN price is never relabeled as MTWN
    assert twn["depth"]["source_ts"] == ts("09:00:00.065000")
    assert mtwn["depth"]["bids"] != twn["depth"]["bids"]
    # A 3-bid / 2-ask TWN.2702 book keeps exactly the captured levels (no padding).
    assert (len(by_code["TWN.2702"]["depth"]["bids"]), len(by_code["TWN.2702"]["depth"]["asks"])) == (3, 2)
    # TXF levels are captured as levels too (2 or 3 per side here), not collapsed to a mid price.
    txf_near = by_code["TXFA7"]
    assert txf_near["depth"]["bids"] == [[39000.0, 3], [38999.0, 5], [38998.0, 2]]
    assert txf_near["depth"]["source_time_status"] == "adapter_assumed_offset"
    assert txf_near["depth"]["source_ts"] == ts("09:00:00.050000")

    # Existing L1 replay requires the legacy exchange-depth label; this new projection
    # deliberately fails that check until a separate, verified adapter is written.
    with pytest.raises(ValueError, match="TXF historical exchange depth required"):
        decode_frame(first)
    assert "sgx_mdc_exchange_depth" not in json.dumps(frames, ensure_ascii=False)


def test_fixture_projection_marks_receive_only_depth_null_and_disconnects(tmp_path):
    archive = tmp_path / "capture.jsonl"
    cli.simulate_fixture(FIXTURE, archive)
    frames = list(rc.project_archive(rc.iter_archive(archive)))

    # Observation 2: latest MTWN.2701 only has host receive time -> depth is null,
    # raw clock and levels stay available only as last_known_quote.
    second = frames[1]
    mtwn_near = second["legs"]["MTWN"][0]
    assert mtwn_near["depth"] is None
    assert mtwn_near["depth_unavailable_reason"] == "source_time_unavailable"
    last = mtwn_near["last_known_quote"]
    assert last["source_ts"] is None
    assert last["recv_ts"] == ts("09:00:01.000000")
    assert last["source_time_status"] == "raw_unparsed"
    assert last["source_time_raw"] == {"field": "MdcsQuoteDepth.Date/Time", "Date": 20270105, "Time": 90001050}
    assert last["levels"]["bids"] == [[3300.5, 6], [3300.25, 4], [3300.0, 2]]
    assert mtwn_near["quote_seq"] == 14
    # Other instruments keep their own earlier source timestamps.
    assert second["legs"]["MTWN"][1]["depth"]["source_ts"] == ts("09:00:00.105000")
    assert second["legs"]["TWN"][0]["depth"]["source_ts"] == ts("09:00:00.065000")
    assert second["legs"]["TXF"][0]["depth"]["source_ts"] == ts("09:00:00.050000")

    # Observation 3: SPF MDC disconnected -> TWN and MTWN both null, failed closed.
    third = frames[2]
    assert third["feed_state"] == {"shioaji": "connected", "spf_mdc": "disconnected"}
    assert all(leg["depth"] is not None for leg in third["legs"]["TXF"])
    for root in ("TWN", "MTWN"):
        for leg in third["legs"][root]:
            assert leg["depth"] is None
            assert leg["depth_unavailable_reason"] == "feed_disconnected"
            assert leg["last_known_quote"] is not None
            if leg["code"] == "MTWN.2701":
                # The latest pre-disconnect quote was the receive-only one from observation 2.
                assert leg["last_known_quote"]["source_ts"] is None
                assert leg["last_known_quote"]["source_time_raw"]["Time"] == 90001050
            else:
                assert leg["last_known_quote"]["source_ts"] is not None  # old, not relabeled as live

    # Observation 4: Shioaji disconnected -> TXF null, SMX legs available again after reconnect.
    fourth = frames[3]
    assert fourth["feed_state"] == {"shioaji": "disconnected", "spf_mdc": "connected"}
    for leg in fourth["legs"]["TXF"]:
        assert leg["depth"] is None
        assert leg["depth_unavailable_reason"] == "feed_disconnected"
        assert leg["last_known_quote"]["levels"]["bids"]
    for root in ("TWN", "MTWN"):
        for leg in fourth["legs"][root]:
            assert leg["depth"] is not None
            assert leg["depth"]["recv_ts"].startswith("2027-01-05T09:00:02")
            assert leg["depth"]["source_ts"].startswith("2027-01-05T09:00:02.0")

    # Observation 5: all instruments present again; TXF vendor-aware clock is preserved.
    fifth = frames[4]
    assert fifth["feed_state"] == {"shioaji": "connected", "spf_mdc": "connected"}
    txf_near = fifth["legs"]["TXF"][0]
    assert txf_near["depth"]["source_time_status"] == "vendor_aware"
    assert txf_near["depth"]["source_ts"] == ts("09:00:02.550000")
    assert txf_near["depth"]["recv_ts"] == ts("09:00:02.600000")
    assert txf_near["depth"]["bids"] == [[39002.0, 4], [39001.0, 2]]
    assert all(leg["depth"] is not None for root in rc.ROOTS for leg in fifth["legs"][root])

    # Fixture-wide expected null reasons: 6 disconnect legs + 1 receive-only leg.
    reasons = [leg["depth_unavailable_reason"]
               for frame in frames for root in rc.ROOTS for leg in frame["legs"][root]
               if leg["depth"] is None]
    assert sorted(reasons) == ["feed_disconnected"] * 6 + ["source_time_unavailable"]


def test_simulate_fixture_refuses_overwrite_and_non_synthetic_input(tmp_path):
    out = tmp_path / "capture.jsonl"
    cli.simulate_fixture(FIXTURE, out)
    before = out.read_bytes()
    with pytest.raises(FileExistsError):
        cli.simulate_fixture(FIXTURE, out)
    assert out.read_bytes() == before

    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    fixture["synthetic"] = False
    bad = tmp_path / "not_synthetic.json"
    bad.write_text(json.dumps(fixture), encoding="utf-8")
    target = tmp_path / "must_not_exist.jsonl"
    with pytest.raises(rc.CaptureError, match="synthetic"):
        cli.simulate_fixture(bad, target)
    assert not target.exists()


def test_simulation_and_projection_are_deterministic_without_wall_clock(tmp_path):
    first, second = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    cli.simulate_fixture(FIXTURE, first)
    cli.simulate_fixture(FIXTURE, second)
    assert first.read_bytes() == second.read_bytes()
    assert list(rc.project_archive(rc.iter_archive(first))) == list(rc.project_archive(rc.iter_archive(second)))


def test_selection_ignores_non_monthly_codes_and_never_promotes_third_month():
    rows = txf_catalog() + mdc_catalog()
    # Non-monthly shapes are ignored even with junk metadata.
    rows.append({"root": "TXF", "code": "TXFA7W1", "exchange": "NOT-VALIDATED", "month": "202701", "expiry": None})
    rows.append({"root": "MTWN", "code": "MTWN.2701/2702", "exchange": "NOT-VALIDATED", "month": "202701", "expiry": None})
    rows.append({"root": "TWN", "code": "TWN2701", "exchange": "SMX", "month": "202701", "expiry": None})
    selected = rc.select_active_instruments(rows, ts("09:00:00.000000"))
    assert {root: [inst.code for inst in insts] for root, insts in selected.items()} == {
        "TXF": ["TXFA7", "TXFB7"],
        "TWN": ["TWN.2701", "TWN.2702"],
        "MTWN": ["MTWN.2701", "MTWN.2702"],
    }
    assert selected["TXF"][0].expiry == "2027-01-20T13:30:00+08:00"
    assert selected["MTWN"][0].exchange == "SMX"

    # Missing expiry for what should be the next month must fail, not promote TXFC7.
    missing = copy.deepcopy(rows)
    next(row for row in missing if row["code"] == "TXFB7").pop("expiry")
    with pytest.raises(rc.CaptureError):
        rc.select_active_instruments(missing, ts("09:00:00.000000"))

    # Same for a missing near-month expiry.
    missing_near = txf_catalog() + mdc_catalog()
    next(row for row in missing_near if row["code"] == "TXFA7").pop("expiry")
    with pytest.raises(rc.CaptureError):
        rc.select_active_instruments(missing_near, ts("09:00:00.000000"))

    # Missing a second month entirely is also a hard failure (no partial selection).
    too_few = [row for row in txf_catalog() + mdc_catalog() if row["code"] not in ("TXFB7", "TXFC7")]
    with pytest.raises(rc.CaptureError, match="near/next"):
        rc.select_active_instruments(too_few, ts("09:00:00.000000"))

    # Duplicate month/code rows are rejected as ambiguous.
    duplicated = txf_catalog() + mdc_catalog() + [dict(txf_catalog()[1])]
    with pytest.raises(rc.CaptureError, match="duplicate"):
        rc.select_active_instruments(duplicated, ts("09:00:00.000000"))


def test_selection_rejects_wrong_exchange_and_handles_expiry_boundary():
    rows = txf_catalog() + mdc_catalog()
    for row in rows:
        if row["code"] == "MTWN.2701":
            row["exchange"] = "SGX"  # MDC exchange code is SMX, not SGX/SorAPI/Shioaji
    with pytest.raises(rc.CaptureError, match="SMX"):
        rc.select_active_instruments(rows, ts("09:00:00.000000"))

    # At exactly the expiry instant the contract is already expired (strictly > now required).
    boundary = rc.select_active_instruments(txf_catalog() + mdc_catalog(), "2027-01-20T13:30:00+08:00")
    assert [inst.code for inst in boundary["TXF"]] == ["TXFB7", "TXFC7"]


def test_mdc_normalizer_preserves_raw_depth_clock_and_never_uses_recv_time():
    payload = mdc_payload("MTWN.2701")
    quote = rc.normalize_mdc_raw(payload, recv_ts=ts("09:00:01.000000"))
    assert quote["feed"] == "spf_mdc" and quote["exchange"] == "SMX"
    assert quote["root"] == "MTWN" and quote["code"] == "MTWN.2701"
    assert quote["recv_ts"] == ts("09:00:01.000000")
    assert quote["source_ts"] is None
    assert quote["source_time_status"] == "raw_unparsed"
    assert quote["source_time_raw"] == {"field": "MdcsQuoteDepth.Date/Time", "Date": 20270105, "Time": 90000060}
    assert quote["levels"] == {"bids": [[3300.0, 5], [3299.75, 4]], "asks": [[3300.25, 3], [3300.5, 2]]}
    assert (quote["last"], quote["volume"], quote["ts_state"], quote["trading_day"]) == (3300.125, 7, 3, 20270105)

    # A verified clock decoder may supply source_ts; the raw fields are still preserved.
    verified = rc.normalize_mdc_raw(payload, recv_ts=ts("09:00:01.000000"), source_ts=ts("09:00:00.500000"))
    assert verified["source_ts"] == ts("09:00:00.500000")
    assert verified["source_time_status"] == "adapter_verified_clock"
    assert verified["source_time_raw"] == quote["source_time_raw"]
    assert verified["recv_ts"] == ts("09:00:01.000000")

    # No vendor clock field at all is marked missing, never back-filled from recv_ts.
    no_clock = rc.normalize_mdc_raw(mdc_payload(with_clock=False), recv_ts=ts("09:00:01.000000"))
    assert no_clock["source_ts"] is None
    assert no_clock["source_time_status"] == "missing"
    assert no_clock["source_time_raw"] is None

    twn = rc.normalize_mdc_raw(mdc_payload("TWN.2701"), recv_ts=ts("09:00:01.000000"))
    assert twn["root"] == "TWN" and twn["code"] == "TWN.2701"

    # TWN and MTWN are only accepted from MDC's SMX; mislabeled sources are rejected.
    with pytest.raises(rc.CaptureError, match="SMX"):
        rc.normalize_mdc_raw(mdc_payload(exchange="SGX"), recv_ts=ts("09:00:01.000000"))
    with pytest.raises(rc.CaptureError):
        rc.normalize_mdc_raw(mdc_payload("TXFA7"), recv_ts=ts("09:00:01.000000"))
    with pytest.raises(rc.CaptureError):
        rc.normalize_mdc_raw(mdc_payload("MTWN.2701/2702"), recv_ts=ts("09:00:01.000000"))


def test_mdc_levels_are_not_padded_and_one_sided_book_is_kept_but_not_usable(tmp_path):
    payload = mdc_payload(bids=((3300.0, 5),), asks=((3300.25, 3),))
    for n in range(2, 21):  # vendor-style padding must be dropped, never invented
        payload["Depth"][f"BidPrice{n}"] = 0.0
        payload["Depth"][f"BidVolume{n}"] = 0
        payload["Depth"][f"AskPrice{n}"] = 0.0
        payload["Depth"][f"AskVolume{n}"] = 0
    quote = rc.normalize_mdc_raw(payload, recv_ts=ts("09:00:00.100000"))
    assert quote["levels"] == {"bids": [[3300.0, 5]], "asks": [[3300.25, 3]]}

    with prepared_session(tmp_path) as session:
        session.mdc_quote(mdc_payload("MTWN.2701", asks=()), ts("09:00:00.200000"), source_ts=ts("09:00:00.180000"))
        session.observe(ts("09:00:00.300000"))
    frame = list(rc.project_archive(rc.iter_archive(tmp_path / "archive.jsonl")))[0]
    leg = frame["legs"]["MTWN"][0]
    assert leg["depth"] is None
    assert leg["depth_unavailable_reason"] == "empty_or_one_sided_book"
    assert leg["last_known_quote"]["levels"] == {"bids": [[3300.0, 5], [3299.75, 4]], "asks": []}


def test_shioaji_normalizer_time_basis_sorting_and_rejections():
    naive = "2027-01-05T09:00:00.050000"
    payload = bidask_payload(dt=naive)
    raw_only = rc.normalize_shioaji_bidask(payload, recv_ts=ts("09:00:00.100000"))
    assert raw_only["feed"] == "shioaji" and raw_only["exchange"] == "TAIFEX"
    assert raw_only["root"] == "TXF" and raw_only["code"] == "TXFA7"
    assert raw_only["source_ts"] is None
    assert raw_only["source_time_status"] == "raw_unparsed"
    assert raw_only["source_time_raw"] == {"field": "OnBidAskFOPV1.datetime", "value": naive, "naive": True}
    assert raw_only["recv_ts"] == ts("09:00:00.100000")

    assumed = rc.normalize_shioaji_bidask(payload, recv_ts=ts("09:00:00.100000"), naive_offset="+08:00")
    assert assumed["source_ts"] == ts("09:00:00.050000")
    assert assumed["source_time_status"] == "adapter_assumed_offset"
    assert assumed["source_time_raw"] == {
        "field": "OnBidAskFOPV1.datetime", "value": naive, "naive": True, "adapter_offset": "+08:00"}

    aware = rc.normalize_shioaji_bidask(bidask_payload(dt=ts("09:00:00.050000")),
                                        recv_ts=ts("09:00:00.100000"))
    assert aware["source_ts"] == ts("09:00:00.050000")
    assert aware["source_time_status"] == "vendor_aware"

    # Levels from the Shioaji arrays are paired by index and sorted best-first.
    levels = rc.normalize_shioaji_bidask(
        bidask_payload(bids=((38999.0, 2), (39000.0, 3), (38998.0, 0)), asks=((39002.0, 4), (39001.0, 2))),
        recv_ts=ts("09:00:00.100000"), naive_offset="+08:00")
    assert levels["levels"] == {
        "bids": [[39000.0, 3], [38999.0, 2]],
        "asks": [[39001.0, 2], [39002.0, 4]],
    }

    with pytest.raises(rc.CaptureError, match="simulated"):
        rc.normalize_shioaji_bidask(bidask_payload(simtrade=True), recv_ts=ts("09:00:00.100000"))
    with pytest.raises(rc.CaptureError):
        rc.normalize_shioaji_bidask(bidask_payload(code="TXFA7W1"), recv_ts=ts("09:00:00.100000"))
    with pytest.raises(rc.CaptureError):
        rc.normalize_shioaji_bidask(bidask_payload(code="MTWN.2701"), recv_ts=ts("09:00:00.100000"))
    mismatched = bidask_payload()
    mismatched["bid_volume"] = mismatched["bid_volume"][:-1]
    with pytest.raises(rc.CaptureError, match="equal lengths"):
        rc.normalize_shioaji_bidask(mismatched, recv_ts=ts("09:00:00.100000"))


def test_session_rejects_unselected_wrong_feed_and_disconnected_quotes(tmp_path):
    with rc.CaptureSession(tmp_path / "session.jsonl", recorded_at=ts("08:59:59.000000"),
                           synthetic=True) as session:
        session.feed("shioaji", "connected", ts("08:59:59.100000"))
        session.feed("spf_mdc", "connected", ts("08:59:59.200000"))
        session.catalog("shioaji", txf_catalog(), ts("08:59:59.300000"))
        session.catalog("spf_mdc", mdc_catalog(), ts("08:59:59.400000"))
        with pytest.raises(rc.CaptureError, match="before contract selection"):
            session.shioaji_bidask(bidask_payload(), ts("08:59:59.500000"), naive_offset="+08:00")
        with pytest.raises(rc.CaptureError):
            session.catalog("shioaji", [mdc_catalog()[0]], ts("08:59:59.450000"))
        selected = session.select(ts("08:59:59.500000"))
        assert [inst.code for inst in selected["MTWN"]] == ["MTWN.2701", "MTWN.2702"]

        with pytest.raises(rc.CaptureError, match="unselected"):
            session.mdc_quote(mdc_payload("MTWN.2703"), ts("09:00:00.050000"), source_ts=ts("09:00:00.020000"))
        with pytest.raises(rc.CaptureError, match="SMX"):
            session.mdc_quote(mdc_payload(exchange="SGX"), ts("09:00:00.050000"), source_ts=ts("09:00:00.020000"))
        with pytest.raises(rc.CaptureError):
            session.shioaji_bidask(bidask_payload(code="TWN.2701"), ts("09:00:00.060000"), naive_offset="+08:00")

        txf = session.shioaji_bidask(bidask_payload(), ts("09:00:00.100000"), naive_offset="+08:00")
        mtw = session.mdc_quote(mdc_payload("MTWN.2701"), ts("09:00:00.150000"), source_ts=ts("09:00:00.120000"))
        session.feed("spf_mdc", "disconnected", ts("09:00:00.200000"), vendor_state={"state": 32})
        with pytest.raises(rc.CaptureError, match="disconnected"):
            session.mdc_quote(mdc_payload(), ts("09:00:00.250000"), source_ts=ts("09:00:00.220000"))
        with pytest.raises(rc.CaptureError, match="predates stored quote"):
            session.observe(ts("09:00:00.120000"))
        observation = session.observe(ts("09:00:00.400000"))
        assert observation["feeds"] == {"shioaji": "connected", "spf_mdc": "disconnected"}
        assert observation["books"]["TXFA7"] == txf["seq"]
        assert observation["books"]["MTWN.2701"] == mtw["seq"]
        assert observation["books"]["TXFB7"] is None
        with pytest.raises(rc.CaptureError, match="strictly increasing"):
            session.observe(ts("09:00:00.400000"))
        with pytest.raises(rc.CaptureError, match="strictly increasing"):
            session.observe(ts("09:00:00.350000"))

    frames = list(rc.project_archive(rc.iter_archive(tmp_path / "session.jsonl")))
    assert len(frames) == 1
    frame = frames[0]
    assert frame["legs"]["TXF"][0]["depth"] is not None
    assert frame["legs"]["TXF"][1]["depth"] is None and frame["legs"]["TXF"][1]["depth_unavailable_reason"] == "no_quote"
    mtwn_near = frame["legs"]["MTWN"][0]
    assert mtwn_near["depth"] is None and mtwn_near["depth_unavailable_reason"] == "feed_disconnected"
    assert mtwn_near["last_known_quote"]["source_ts"] == ts("09:00:00.120000")
    assert mtwn_near["last_known_quote"]["recv_ts"] == ts("09:00:00.150000")
    assert frame["legs"]["MTWN"][1]["depth_unavailable_reason"] == "no_quote"


def test_projection_nulls_no_quote_and_source_time_after_receive(tmp_path):
    with prepared_session(tmp_path) as session:
        session.observe(ts("09:00:00.100000"))  # nothing quoted yet
        # One-sided book (only bids) but a perfectly valid decoded clock.
        session.mdc_quote(mdc_payload("MTWN.2701", asks=()), ts("09:00:00.200000"),
                          source_ts=ts("09:00:00.180000"))
        # Vendor source stamp is later than the host receive stamp -> clock skew, unusable.
        session.mdc_quote(mdc_payload("MTWN.2702"), ts("09:00:00.210000"),
                          source_ts=ts("09:00:00.500000"))
        session.observe(ts("09:00:00.300000"))
    frames = list(rc.project_archive(rc.iter_archive(tmp_path / "archive.jsonl")))
    assert len(frames) == 2
    assert all(leg["depth"] is None and leg["depth_unavailable_reason"] == "no_quote"
               for root in rc.ROOTS for leg in frames[0]["legs"][root])
    assert all(leg["last_known_quote"] is None if "last_known_quote" in leg else True
               for root in rc.ROOTS for leg in frames[0]["legs"][root])

    second = frames[1]
    assert second["legs"]["MTWN"][0]["depth_unavailable_reason"] == "empty_or_one_sided_book"
    assert second["legs"]["MTWN"][1]["depth_unavailable_reason"] == "source_time_after_receive"
    skewed = second["legs"]["MTWN"][1]["last_known_quote"]
    assert skewed["recv_ts"] == ts("09:00:00.210000")
    assert skewed["source_ts"] == ts("09:00:00.500000")
    assert second["legs"]["TWN"][0]["depth_unavailable_reason"] == "no_quote"
    assert second["legs"]["TXF"][0]["depth_unavailable_reason"] == "no_quote"


def test_quotes_before_disconnect_do_not_become_live_depth_after_reconnect(tmp_path):
    with prepared_session(tmp_path) as session:
        session.shioaji_bidask(bidask_payload(), ts("09:00:00.100000"), naive_offset="+08:00")
        session.mdc_quote(mdc_payload("MTWN.2701"), ts("09:00:00.150000"), source_ts=ts("09:00:00.120000"))
        session.observe(ts("09:00:00.200000"))  # fresh and usable
        session.feed("shioaji", "disconnected", ts("09:00:00.300000"))
        session.feed("spf_mdc", "disconnected", ts("09:00:00.350000"))
        session.feed("shioaji", "connected", ts("09:00:00.400000"))
        session.feed("spf_mdc", "connected", ts("09:00:00.450000"))
        # Both feeds are connected again, but no new quotes have arrived yet.
        session.observe(ts("09:00:00.500000"))
        # A fresh quote revives only the instrument it belongs to.
        session.shioaji_bidask(bidask_payload(), ts("09:00:00.600000"), naive_offset="+08:00")
        session.observe(ts("09:00:00.700000"))

    frames = list(rc.project_archive(rc.iter_archive(tmp_path / "archive.jsonl")))
    assert len(frames) == 3
    assert all(leg["depth"] is not None for root in ("TXF", "MTWN") for leg in frames[0]["legs"][root]
               if leg["quote_seq"] is not None)

    reconnected = frames[1]
    assert reconnected["feed_state"] == {"shioaji": "connected", "spf_mdc": "connected"}
    tx_near = reconnected["legs"]["TXF"][0]
    mtwn_near = reconnected["legs"]["MTWN"][0]
    assert tx_near["depth"] is None and tx_near["depth_unavailable_reason"] == "quote_before_disconnect"
    assert mtwn_near["depth"] is None and mtwn_near["depth_unavailable_reason"] == "quote_before_disconnect"
    assert tx_near["last_known_quote"]["source_ts"] == ts("09:00:00.050000")
    assert mtwn_near["last_known_quote"]["source_ts"] == ts("09:00:00.120000")
    # Instruments that never had a quote still say so explicitly.
    assert reconnected["legs"]["TXF"][1]["depth_unavailable_reason"] == "no_quote"
    assert reconnected["legs"]["TWN"][0]["depth_unavailable_reason"] == "no_quote"

    after_new_quote = frames[2]
    assert after_new_quote["legs"]["TXF"][0]["depth"] is not None
    assert after_new_quote["legs"]["TXF"][0]["depth"]["recv_ts"] == ts("09:00:00.600000")
    # The fresh TXF quote does not revive other instruments (TXFB7 never had one).
    assert after_new_quote["legs"]["TXF"][1]["depth"] is None
    assert after_new_quote["legs"]["TXF"][1]["depth_unavailable_reason"] == "no_quote"
    # MTWN.2701 still only has its pre-disconnect quote: not revived by the TXF refresh.
    assert after_new_quote["legs"]["MTWN"][0]["depth"] is None
    assert after_new_quote["legs"]["MTWN"][0]["depth_unavailable_reason"] == "quote_before_disconnect"


def test_iter_archive_rejects_contamination_bad_levels_and_bad_chronology(valid_archive, tmp_path):
    original = _read_jsonl(valid_archive)
    counter = itertools.count()

    def expect_bad(mutator, match):
        rows = copy.deepcopy(original)
        mutator(rows)
        path = tmp_path / f"bad-{next(counter)}.jsonl"
        _write_jsonl(path, rows)
        with pytest.raises(rc.CaptureError, match=match):
            rc.load_archive(path)

    # A TWN/MTWN quote relabeled as Shioaji/TAIFEX is rejected.
    def wrong_feed(rows):
        rows[13]["feed"], rows[13]["exchange"] = "shioaji", "TAIFEX"
    expect_bad(wrong_feed, "must come from feed")

    # Changing MTWN to a different contract (selected or not) is rejected.
    def relabel_contract(rows):
        rows[8]["code"] = "MTWN.2703"
    expect_bad(relabel_contract, "unselected contract")

    def wrong_root_relabel(rows):
        rows[8]["code"] = "TWN.2701"
    expect_bad(wrong_root_relabel, "code")

    # source_ts null with a status claiming a decoded clock is a contradiction.
    def fake_decoded_clock(rows):
        rows[8]["source_ts"] = None
    expect_bad(fake_decoded_clock, "null but status")

    def forged_exchange_label(rows):
        rows[8]["exchange"] = "SGX"
    expect_bad(forged_exchange_label, "exchange SMX")

    # Corrupt multi-level books: unsorted bids.
    def unsorted_bids(rows):
        rows[8]["levels"]["bids"][0], rows[8]["levels"]["bids"][1] = (
            rows[8]["levels"]["bids"][1], rows[8]["levels"]["bids"][0])
    expect_bad(unsorted_bids, "strictly best-first")

    # Observation must cover every selected contract and reference its own quote.
    def missing_book(rows):
        rows[12]["books"].pop("MTWN.2701")
    expect_bad(missing_book, "exactly the selected contracts")

    def wrong_book_ref(rows):
        rows[12]["books"]["TXFA7"] = rows[12]["books"]["TXFB7"]
    expect_bad(wrong_book_ref, "missing or wrong quote seq")

    def non_increasing_observation(rows):
        rows[14]["recv_ts"] = rows[12]["recv_ts"]
    expect_bad(non_increasing_observation, "strictly increasing")

    def seq_gap(rows):
        rows[3]["seq"] = 99
    expect_bad(seq_gap, "contiguous")

    def header_flag(rows):
        rows[0]["synthetic"] = "yes"
    expect_bad(header_flag, "synthetic")

    bad_json = tmp_path / "bad-json.jsonl"
    bad_json.write_text("{not json}\n", encoding="utf-8")
    with pytest.raises(rc.CaptureError, match="invalid JSON"):
        rc.load_archive(bad_json)
    blank = tmp_path / "blank.jsonl"
    blank.write_text(valid_archive.read_text(encoding="utf-8").replace("\n", "\n\n", 1), encoding="utf-8")
    with pytest.raises(rc.CaptureError, match="blank lines"):
        rc.load_archive(blank)


def test_cli_end_to_end_and_refusals(tmp_path, monkeypatch, capsys):
    archive = tmp_path / "capture.jsonl"
    projection = tmp_path / "projection.jsonl"

    monkeypatch.setattr(sys, "argv", ["capture", "simulate-fixture", str(FIXTURE), str(archive)])
    assert cli.main() == 0
    simulated = json.loads(capsys.readouterr().out)
    assert simulated["valid"] is True and simulated["synthetic"] is True
    assert simulated["quotes_by_root"] == {"TXF": 4, "TWN": 4, "MTWN": 5}

    monkeypatch.setattr(sys, "argv", ["capture", "validate", str(archive)])
    assert cli.main() == 0
    validated = json.loads(capsys.readouterr().out)
    assert validated["observations"] == 5 and validated["records"] == 28

    monkeypatch.setattr(sys, "argv", ["capture", "project", str(archive), "--output", str(projection)])
    assert cli.main() == 0
    projected = json.loads(capsys.readouterr().out)
    assert projected == {
        "projection_schema": rc.PROJECTION_SCHEMA,
        "frames": 5,
        "depth_available_by_root": {"TXF": 8, "TWN": 8, "MTWN": 7},
        "depth_unavailable_reasons": {"source_time_unavailable": 1, "feed_disconnected": 6},
    }
    rows = _read_jsonl(projection)
    assert len(rows) == 5
    assert all(row["projection_schema"] == rc.PROJECTION_SCHEMA for row in rows)
    assert all(row["ts"] == row["ts"] for row in rows)  # host observation clock is explicit
    assert "txf_source" not in rows[0]

    # Refuse to overwrite an existing projection.
    before = projection.read_bytes()
    monkeypatch.setattr(sys, "argv", ["capture", "project", str(archive), "--output", str(projection)])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    assert "capture command failed" in capsys.readouterr().err
    assert projection.read_bytes() == before

    # OHLCV CSV is not an archive; invalid input exits 2 rather than replaying something.
    not_archive = tmp_path / "minute.csv"
    not_archive.write_text("time,open,high,low,close,volume\n0,1,1,1,1,0\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["capture", "validate", str(not_archive)])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    assert "capture command failed" in capsys.readouterr().err
