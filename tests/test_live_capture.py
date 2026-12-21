"""Offline tests for the live capture adapters (no Shioaji/MDC SDK import)."""

from __future__ import annotations

import tempfile
from datetime import datetime
from pathlib import Path

from tw_futures.monitor.live_capture import (
    attach_shioaji_txf,
    make_mdc_quotation_callback,
    mdc_quotation_dict,
)
from tw_futures.monitor.readonly_capture import CaptureSession, TAIPEI, iter_archive


def _inst(root, code, month, expiry):
    return {"root": root, "code": code, "exchange": "TAIFEX" if root == "TXF" else "SMX",
            "month": month, "expiry": expiry.isoformat()}


def _make_session(tmp: Path) -> CaptureSession:
    now = datetime(2026, 12, 21, tzinfo=TAIPEI)
    session = CaptureSession(tmp / "raw.jsonl", recorded_at=now, synthetic=True)
    session.feed("shioaji", "connected", now)
    session.feed("spf_mdc", "connected", now)
    jan = datetime(2027, 1, 20, 13, 30, tzinfo=TAIPEI)
    feb = datetime(2027, 2, 17, 13, 30, tzinfo=TAIPEI)
    session.catalog("shioaji", [
        _inst("TXF", "TXFA7", "202701", jan), _inst("TXF", "TXFB7", "202702", feb),
    ], now)
    session.catalog("spf_mdc", [
        _inst("TWN", "TWN.2701", "202701", jan), _inst("TWN", "TWN.2702", "202702", feb),
        _inst("MTWN", "MTWN.2701", "202701", jan), _inst("MTWN", "MTWN.2702", "202702", feb),
    ], now)
    session.select(now)
    return session


class _Ptr:
    def __init__(self, obj):
        self.contents = obj


class _FakeDepth:
    Date = 20270120
    Time = 100000
    BidPrice1 = 100.0
    BidVolume1 = 5
    AskPrice1 = 100.5
    AskVolume1 = 6

    def __getattr__(self, name):
        if name.startswith(("BidPrice", "AskPrice")):
            return 0.0
        if name.startswith(("BidVolume", "AskVolume")):
            return 0
        raise AttributeError(name)


class _FakeBasic:
    TsState = 1
    TradingDay = 20270120


class _FakeDeal:
    LastPrice = 100.0
    Volume = 100


class _FakeQuotation:
    Exchange = b"SMX"
    Commodity = b"MTWN.2701"
    Basic = _Ptr(_FakeBasic())
    Deal = _Ptr(_FakeDeal())
    Depth = _Ptr(_FakeDepth())


class _FakeApi:
    def on_bidask_fop_v1(self):
        def deco(fn):
            self.callback = fn
            return fn
        return deco


class _FakeBidask:
    code = "TXFA7"
    datetime = datetime(2027, 1, 20, 10, 0, 0)  # naive
    bid_price = [100.0]
    ask_price = [100.5]
    bid_volume = [5]
    ask_volume = [6]
    simtrade = False


def test_mdc_quotation_dict_keeps_raw_clock_and_levels():
    out = mdc_quotation_dict(_FakeQuotation())
    assert out["Exchange"] == "SMX"
    assert out["Commodity"] == "MTWN.2701"
    assert out["Depth"]["Date"] == 20270120
    assert out["Depth"]["Time"] == 100000
    assert out["Depth"]["BidPrice1"] == 100.0
    assert out["Basic"]["TsState"] == 1
    assert out["Deal"]["LastPrice"] == 100.0


def test_shioaji_and_mdc_adapters_archive_quotes():
    with tempfile.TemporaryDirectory() as td:
        session = _make_session(Path(td))
        api = _FakeApi()
        attach_shioaji_txf(session, api)
        api.callback(_FakeBidask())

        mdc_cb = make_mdc_quotation_callback(session)
        mdc_cb(0, [_FakeQuotation()], 0x3)

        session.observe(datetime(2026, 12, 21, 10, 0, 0, tzinfo=TAIPEI))
        session.close()

        kinds = [r["kind"] for r in iter_archive(Path(td) / "raw.jsonl")]
        assert kinds.count("quote") == 2
        quotes = [r for r in iter_archive(Path(td) / "raw.jsonl") if r["kind"] == "quote"]
        mdc = next(q for q in quotes if q["feed"] == "spf_mdc")
        assert mdc["source_time_status"] == "raw_unparsed"  # clock NOT decoded
        assert mdc["source_time_raw"] == {"field": "MdcsQuoteDepth.Date/Time",
                                          "Date": 20270120, "Time": 100000}
        tx = next(q for q in quotes if q["feed"] == "shioaji")
        assert tx["source_time_status"] == "adapter_assumed_offset"  # naive + declared offset
