"""Read-only, offline-testable raw quote capture for TXF, TWN and MTWN.

This module is intentionally independent of broker SDKs: importing it never
loads Shioaji, libMDCApi, credentials, or live state.  It defines a *new raw
archive* (``tw_futures_readonly_raw/v1``) plus a lossless projection
(``tw_futures_readonly_projection/v1``) for a future three-product,
multi-level replay.  It does **not** emit the legacy replay source labels
``taifex_exchange_depth`` or ``sgx_mdc_exchange_depth``: both raw vendor
clocks still need verification before anyone may call this exchange depth.

Architecture::

    vendor callback payload (Shioaji bidask / MDC quotation)
        -> normalize_* (keeps raw clock fields, never fills source time)
        -> CaptureSession (validates feed/contract/time, appends raw archive)
        -> iter_archive (strict validation)
        -> project_archive (observation frames; unusable depth is null)

The schema and remaining live-capture prerequisites are documented in
``docs/architecture/READONLY_CAPTURE_V1.md``.  See that file before wiring a
live adapter.
"""

from __future__ import annotations

import json
import math
import re
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

TAIPEI = timezone(timedelta(hours=8))

CAPTURE_SCHEMA = "tw_futures_readonly_raw/v1"
PROJECTION_SCHEMA = "tw_futures_readonly_projection/v1"

FEEDS = ("shioaji", "spf_mdc")
ROOTS = ("TXF", "TWN", "MTWN")
ROOT_FEED = {"TXF": "shioaji", "TWN": "spf_mdc", "MTWN": "spf_mdc"}
ROOT_EXCHANGE = {"TXF": "TAIFEX", "TWN": "SMX", "MTWN": "SMX"}
FEED_STATES = ("connected", "disconnected", "unknown")

# ``source_ts`` was decoded by a vendor or by an adapter with a verified
# clock format/zone.  The other two statuses mean source_ts is unknown.
DECODED_STATUSES = frozenset({"vendor_aware", "adapter_assumed_offset", "adapter_verified_clock"})
UNDECODED_STATUSES = frozenset({"raw_unparsed", "missing"})

SOURCE_MAP = {
    "TXF": {
        "feed": "shioaji",
        "exchange": "TAIFEX",
        "interface": "Shioaji on_bidask_fop_v1 (futures/options bid/ask)",
    },
    "TWN": {
        "feed": "spf_mdc",
        "exchange": "SMX",
        "interface": "SPF MDC libMDCApi quotation stream (NOT Shioaji / NOT SorAPI)",
    },
    "MTWN": {
        "feed": "spf_mdc",
        "exchange": "SMX",
        "interface": "SPF MDC libMDCApi quotation stream (NOT Shioaji / NOT SorAPI)",
    },
}

_TXF_MONTH_LETTERS = "ABCDEFGHIJKL"
_TXF_MONTHLY_CODE = re.compile(r"^TXF[A-L]\d$")
_MDC_MONTHLY_CODE = re.compile(r"^(TWN|MTWN)\.(\d{2})(\d{2})$")
_MONTH = re.compile(r"^(\d{4})(\d{2})$")


class CaptureError(ValueError):
    """Raised when a record violates the read-only capture contract."""


# ---------------------------------------------------------------------------
# Basic validation helpers
# ---------------------------------------------------------------------------
def _require(condition: bool, message: str) -> None:
    if not condition:
        raise CaptureError(message)


def parse_aware(value: Any, field: str = "timestamp") -> datetime:
    """Return an aware datetime.  Naive values are rejected, never guessed."""
    if isinstance(value, datetime):
        ts = value
    elif isinstance(value, str):
        text = value.strip()
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        try:
            ts = datetime.fromisoformat(text)
        except ValueError as exc:
            raise CaptureError(f"{field}: invalid ISO-8601 timestamp {value!r}") from exc
    else:
        raise CaptureError(f"{field}: timestamp must be an ISO-8601 string")
    if ts.utcoffset() is None:
        raise CaptureError(f"{field}: an explicit UTC offset is required")
    return ts


def _canonical_ts(value: Any, field: str) -> str:
    return parse_aware(value, field).isoformat()


def _as_text(value: Any) -> Any:
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).decode("utf-8", errors="replace").strip("\x00 ")
    if isinstance(value, str):
        return value.strip("\x00 ")
    return value


def _field(obj: Any, name: str) -> Any:
    """Read a PascalCase or lower-camel vendor field from a mapping or object."""
    if obj is None:
        return None
    lower = name[:1].lower() + name[1:]
    if isinstance(obj, Mapping):
        for key in (name, lower):
            if key in obj:
                return obj[key]
        return None
    for key in (name, lower):
        if hasattr(obj, key):
            return getattr(obj, key)
    return None


def _first_struct(value: Any, probe: str) -> Any:
    """Vendor arrays are ``Struct[1]`` in ctypes; accept the element directly too."""
    if value is None or isinstance(value, Mapping) or hasattr(value, probe):
        return value
    try:
        return value[0]
    except (TypeError, IndexError, KeyError):
        return value


def _optional_int(value: Any, field: str) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, bool):
        raise CaptureError(f"{field}: boolean is not an integer value")
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    raise CaptureError(f"{field}: integer value required")


def _optional_float(value: Any, field: str) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CaptureError(f"{field}: numeric value required")
    number = float(value)
    if not math.isfinite(number):
        raise CaptureError(f"{field}: finite number required")
    return number


def _clean_side(levels: Iterable[Tuple[Any, Any]], *, descending: bool, field: str) -> List[List[Any]]:
    """Keep only usable vendor levels, sort best-first, and never pad levels."""
    clean: Dict[float, int] = {}
    for price, size in levels:
        if price is None or size is None:
            continue
        if isinstance(price, bool) or not isinstance(price, (int, float)):
            raise CaptureError(f"{field}: price must be numeric")
        p = float(price)
        if not math.isfinite(p):
            raise CaptureError(f"{field}: price must be finite")
        if p <= 0:
            continue  # vendor padding / empty slot, not a fabricated quote
        if isinstance(size, bool):
            raise CaptureError(f"{field}: volume must be an integer")
        if isinstance(size, int):
            n = size
        elif isinstance(size, float) and size.is_integer():
            n = int(size)
        else:
            raise CaptureError(f"{field}: volume must be an integer")
        if n <= 0:
            continue
        if p in clean:
            raise CaptureError(f"{field}: duplicate price level {p}")
        clean[p] = n
    return [[p, clean[p]] for p in sorted(clean, reverse=descending)]


def _validate_code(root: str, code: Any) -> None:
    _require(isinstance(code, str), "contract code must be a string")
    if root == "TXF":
        _require(bool(_TXF_MONTHLY_CODE.fullmatch(code)),
                 f"TXF code {code!r} is not a standard monthly TXF contract")
    elif root in ("TWN", "MTWN"):
        match = _MDC_MONTHLY_CODE.fullmatch(code)
        _require(match is not None and match.group(1) == root,
                 f"{root} code {code!r} is not an exact monthly contract")
        _require(1 <= int(match.group(3)) <= 12, f"invalid month in code {code!r}")
    else:
        raise CaptureError(f"unknown root {root!r}")


def _is_monthly_shape(root: str, code: Any) -> bool:
    if not isinstance(code, str):
        return False
    if root == "TXF":
        return bool(_TXF_MONTHLY_CODE.fullmatch(code))
    if root in ("TWN", "MTWN"):
        return bool(_MDC_MONTHLY_CODE.fullmatch(code)) and code.startswith(root + ".")
    return False


# ---------------------------------------------------------------------------
# Instruments and selection
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Instrument:
    root: str
    code: str
    exchange: str
    month: str
    expiry: str

    def as_dict(self) -> Dict[str, str]:
        return {"root": self.root, "code": self.code, "exchange": self.exchange,
                "month": self.month, "expiry": self.expiry}


def _instrument_from(row: Any) -> Instrument:
    if isinstance(row, Instrument):
        row = row.as_dict()
    _require(isinstance(row, Mapping), "instrument metadata must be a mapping")
    root = row.get("root")
    _require(root in ROOTS, f"unknown root {root!r}")
    code = row.get("code")
    _validate_code(root, code)
    _require(row.get("exchange") == ROOT_EXCHANGE[root],
             f"{root} must use exchange {ROOT_EXCHANGE[root]}, got {row.get('exchange')!r}")
    month = row.get("month")
    _require(isinstance(month, str) and bool(_MONTH.fullmatch(month)) and 1 <= int(month[4:]) <= 12,
             f"invalid month {month!r}")
    if root == "TXF":
        expected = f"TXF{_TXF_MONTH_LETTERS[int(month[4:]) - 1]}{int(month[:4]) % 10}"
        _require(code == expected, f"TXF code {code!r} does not match month {month}")
    else:
        _require(code == f"{root}.{month[2:]}", f"{root} code {code!r} does not match month {month}")
    expiry = parse_aware(row.get("expiry"), "expiry")
    _require(expiry.astimezone(TAIPEI).strftime("%Y%m") == month,
             f"expiry {row.get('expiry')!r} is not in contract month {month} (Taipei)")
    return Instrument(root, code, ROOT_EXCHANGE[root], month, expiry.isoformat())


def select_active_instruments(catalog_rows: Iterable[Any], now: Any) -> Dict[str, Tuple[Instrument, ...]]:
    """Return each root's first two unexpired standard monthly contracts.

    Non-monthly codes (weeklies, spreads, continuous aliases) are ignored: they
    are never substituted for a monthly contract.  A monthly candidate with
    missing/invalid metadata raises instead of being skipped, so failing near
    or next month metadata can never promote a third month.  If a root has
    fewer than two unexpired contracts, it raises (no partial selection).
    """
    now_dt = parse_aware(now, "now")
    grouped: Dict[str, List[Instrument]] = {root: [] for root in ROOTS}
    seen_rows: set = set()
    for row in catalog_rows:
        if isinstance(row, Instrument):
            row = row.as_dict()
        _require(isinstance(row, Mapping), "instrument metadata must be a mapping")
        root = row.get("root")
        _require(root in ROOTS, f"unknown root {root!r}")
        code = row.get("code")
        if not _is_monthly_shape(root, code):
            continue  # weekly/spread/continuous/other alias: never subscribed as a monthly leg
        key = (root, code)
        _require(key not in seen_rows, f"duplicate contract {code!r}")
        seen_rows.add(key)
        inst = _instrument_from(row)
        grouped[root].append(inst)

    selected: Dict[str, Tuple[Instrument, ...]] = {}
    for root in ROOTS:
        rows = grouped[root]
        months = [inst.month for inst in rows]
        _require(len(months) == len(set(months)), f"ambiguous {root} contract months")
        _require(len({inst.code for inst in rows}) == len(rows), f"ambiguous {root} contract codes")
        active = sorted((inst for inst in rows if parse_aware(inst.expiry) > now_dt),
                        key=lambda inst: (inst.month, inst.code))
        _require(len(active) >= 2, f"{root}: near/next unexpired monthly metadata unavailable")
        selected[root] = (active[0], active[1])
    return selected


# ---------------------------------------------------------------------------
# Vendor normalizers (fake payloads in tests; no SDK import)
# ---------------------------------------------------------------------------
def normalize_mdc_raw(raw: Any, *, recv_ts: Any, source_ts: Optional[Any] = None) -> Dict[str, Any]:
    """Normalize one raw ``MdcsQuotation``-shaped MDC quote for TWN or MTWN.

    ``raw`` mirrors the C struct field names (``Exchange``, ``Commodity``,
    ``Basic``, ``Deal``, ``Depth`` with ``BidPrice1``/``BidVolume1`` ...).
    ``MdcsQuoteDepth.Date``/``Time`` are copied verbatim to
    ``source_time_raw``.  Their format and zone are unverified, so this
    function never decodes them.  Pass ``source_ts`` only when an adapter has
    a verified clock decoder; otherwise source_ts stays null.
    """
    recv_dt = parse_aware(recv_ts, "recv_ts")
    exchange = _as_text(_field(raw, "Exchange"))
    _require(exchange == "SMX", f"MDC quote must have exchange SMX, got {exchange!r}")
    commodity = _as_text(_field(raw, "Commodity"))
    _require(isinstance(commodity, str), "MDC Commodity must be a string")
    root = "MTWN" if commodity.startswith("MTWN.") else "TWN" if commodity.startswith("TWN.") else None
    _require(root is not None, f"MDC commodity {commodity!r} is neither TWN nor MTWN")
    _validate_code(root, commodity)

    depth = _first_struct(_field(raw, "Depth"), "BidPrice1")
    basic = _first_struct(_field(raw, "Basic"), "TsState")
    deal = _first_struct(_field(raw, "Deal"), "LastPrice")

    raw_clock: Optional[Dict[str, Any]] = None
    if depth is not None:
        raw_date = _field(depth, "Date")
        raw_time = _field(depth, "Time")
        if raw_date is not None or raw_time is not None:
            raw_clock = {"field": "MdcsQuoteDepth.Date/Time"}
            if raw_date is not None:
                raw_clock["Date"] = int(raw_date)
            if raw_time is not None:
                raw_clock["Time"] = int(raw_time)

    if source_ts is None:
        source_iso = None
        status = "raw_unparsed" if raw_clock is not None else "missing"
    else:
        source_iso = _canonical_ts(source_ts, "source_ts")
        status = "adapter_verified_clock"

    bids_raw = []
    asks_raw = []
    if depth is not None:
        for n in range(1, 21):
            bids_raw.append((_field(depth, f"BidPrice{n}"), _field(depth, f"BidVolume{n}")))
            asks_raw.append((_field(depth, f"AskPrice{n}"), _field(depth, f"AskVolume{n}")))
    levels = {
        "bids": _clean_side(bids_raw, descending=True, field="mdc bids"),
        "asks": _clean_side(asks_raw, descending=False, field="mdc asks"),
    }

    return {
        "kind": "quote",
        "recv_ts": recv_dt.isoformat(),
        "feed": "spf_mdc",
        "exchange": "SMX",
        "root": root,
        "code": commodity,
        "source_ts": source_iso,
        "source_time_status": status,
        "source_time_raw": raw_clock,
        "levels": levels,
        "last": _optional_float(_field(deal, "LastPrice"), "Deal.LastPrice") if deal is not None else None,
        "volume": _optional_int(_field(deal, "Volume"), "Deal.Volume") if deal is not None else None,
        "ts_state": _optional_int(_field(basic, "TsState"), "Basic.TsState") if basic is not None else None,
        "trading_day": _optional_int(_field(basic, "TradingDay"), "Basic.TradingDay") if basic is not None else None,
    }


def _naive_offset_timezone(offset: Any) -> timezone:
    _require(isinstance(offset, str) and bool(offset), "naive_offset must be an explicit UTC offset string")
    try:
        probe = datetime.fromisoformat("2000-01-01T00:00:00" + offset)
    except ValueError as exc:
        raise CaptureError(f"invalid naive_offset {offset!r}") from exc
    if probe.utcoffset() is None:
        raise CaptureError(f"invalid naive_offset {offset!r}")
    return timezone(probe.utcoffset())


def normalize_shioaji_bidask(raw: Any, *, recv_ts: Any, naive_offset: Optional[str] = None) -> Dict[str, Any]:
    """Normalize one Shioaji ``on_bidask_fop_v1`` callback payload for TXF.

    ``raw`` has ``code``, ``datetime``, ``bid_price``, ``ask_price``,
    ``bid_volume``, ``ask_volume`` and ``simtrade``.  A naive vendor datetime
    only becomes source_ts when the adapter explicitly declares the offset it
    relies on (the existing monitor assumes +08:00); otherwise source_ts stays
    null and the raw value is kept.  Simulated quotes are rejected.
    """
    recv_dt = parse_aware(recv_ts, "recv_ts")
    code = _as_text(_field(raw, "code"))
    _validate_code("TXF", code)
    _require(not bool(_field(raw, "simtrade")), "simulated Shioaji quote is not market data")

    bid_price = _field(raw, "bid_price")
    ask_price = _field(raw, "ask_price")
    bid_volume = _field(raw, "bid_volume")
    ask_volume = _field(raw, "ask_volume")
    for name, value in (("bid_price", bid_price), ("ask_price", ask_price),
                        ("bid_volume", bid_volume), ("ask_volume", ask_volume)):
        _require(isinstance(value, (list, tuple)), f"{name} must be a sequence")
    _require(len(bid_price) == len(bid_volume) and len(ask_price) == len(ask_volume),
             "bid/ask price and volume arrays must have equal lengths")
    levels = {
        "bids": _clean_side(zip(bid_price, bid_volume), descending=True, field="shioaji bids"),
        "asks": _clean_side(zip(ask_price, ask_volume), descending=False, field="shioaji asks"),
    }

    raw_clock = _field(raw, "datetime")
    source_iso: Optional[str] = None
    source_time_raw: Optional[Dict[str, Any]] = None
    if raw_clock is None:
        status = "missing"
    else:
        text = raw_clock.isoformat() if isinstance(raw_clock, datetime) else raw_clock
        _require(isinstance(text, str), "Shioaji datetime must be a datetime or string")
        try:
            parsed = datetime.fromisoformat(text.strip().replace("Z", "+00:00").replace("z", "+00:00"))
        except ValueError as exc:
            raise CaptureError(f"Shioaji datetime: invalid ISO-8601 timestamp {text!r}") from exc
        if parsed.utcoffset() is not None:
            source_iso = parsed.isoformat()
            status = "vendor_aware"
            source_time_raw = {"field": "OnBidAskFOPV1.datetime", "value": text, "naive": False}
        else:
            base = {"field": "OnBidAskFOPV1.datetime", "value": text, "naive": True}
            if naive_offset is not None:
                tzinfo = _naive_offset_timezone(naive_offset)
                source_iso = parsed.replace(tzinfo=tzinfo).isoformat()
                status = "adapter_assumed_offset"
                source_time_raw = {**base, "adapter_offset": naive_offset}
            else:
                status = "raw_unparsed"
                source_time_raw = base
    return {
        "kind": "quote",
        "recv_ts": recv_dt.isoformat(),
        "feed": "shioaji",
        "exchange": "TAIFEX",
        "root": "TXF",
        "code": code,
        "source_ts": source_iso,
        "source_time_status": status,
        "source_time_raw": source_time_raw,
        "levels": levels,
        "last": None,
        "volume": None,
        "ts_state": None,
        "trading_day": None,
    }


# ---------------------------------------------------------------------------
# Raw archive validation / reading
# ---------------------------------------------------------------------------
def _validate_levels(levels: Any) -> None:
    _require(isinstance(levels, Mapping) and set(levels) == {"bids", "asks"},
             "levels must contain exactly bids and asks")
    for side, descending in (("bids", True), ("asks", False)):
        rows = levels[side]
        _require(isinstance(rows, list), f"levels.{side} must be a list")
        previous = None
        for pair in rows:
            _require(isinstance(pair, (list, tuple)) and len(pair) == 2,
                     f"levels.{side} entries must be [price, size]")
            price, size = pair
            _require(isinstance(price, (int, float)) and not isinstance(price, bool),
                     f"levels.{side} price must be numeric")
            price = float(price)
            _require(math.isfinite(price) and price > 0, f"levels.{side} price must be positive and finite")
            _require(type(size) is int and size > 0, f"levels.{side} size must be a positive integer")
            if previous is not None:
                _require(price < previous if descending else price > previous,
                         f"levels.{side} must be strictly best-first")
            previous = price


def validate_record(record: Any) -> Dict[str, Any]:
    """Validate one raw archive record and return it unchanged."""
    _require(isinstance(record, Mapping), "archive record must be an object")
    _require(record.get("capture_schema") == CAPTURE_SCHEMA,
             f"capture_schema must be {CAPTURE_SCHEMA!r}")
    seq = record.get("seq")
    _require(type(seq) is int and seq >= 1, "seq must be a positive integer")
    kind = record.get("kind")

    if kind == "header":
        _require(seq == 1, "header must be the first record")
        parse_aware(record.get("recorded_at"), "recorded_at")
        _require(type(record.get("synthetic")) is bool, "header.synthetic must be a boolean")
        _require(isinstance(record.get("producer"), str) and bool(record.get("producer")),
                 "header.producer is required")
        if record.get("note") is not None:
            _require(isinstance(record.get("note"), str), "header.note must be a string")
        return dict(record)

    if kind == "feed":
        _require(record.get("feed") in FEEDS, f"unknown feed {record.get('feed')!r}")
        _require(record.get("state") in ("connected", "disconnected"),
                 "feed state must be connected or disconnected")
        parse_aware(record.get("recv_ts"), "recv_ts")
        if record.get("reason") is not None:
            _require(isinstance(record.get("reason"), str), "feed reason must be a string")
        return dict(record)

    if kind == "catalog":
        feed = record.get("feed")
        _require(feed in FEEDS, f"unknown feed {feed!r}")
        parse_aware(record.get("recv_ts"), "recv_ts")
        rows = record.get("instruments")
        _require(isinstance(rows, list) and bool(rows), "catalog.instruments must be a non-empty list")
        seen_codes: set = set()
        seen_months: set = set()
        for row in rows:
            inst = _instrument_from(row)
            _require(ROOT_FEED[inst.root] == feed,
                     f"{inst.root} metadata cannot come from feed {feed!r}")
            _require(inst.code not in seen_codes, f"duplicate contract {inst.code!r} in catalog")
            _require((inst.root, inst.month) not in seen_months,
                     f"duplicate month {inst.month!r} for {inst.root} in catalog")
            seen_codes.add(inst.code)
            seen_months.add((inst.root, inst.month))
        return dict(record)

    if kind == "selection":
        parse_aware(record.get("recv_ts"), "recv_ts")
        by_root = record.get("by_root")
        _require(isinstance(by_root, Mapping) and set(by_root) == set(ROOTS),
                 "selection.by_root must contain exactly TXF, TWN and MTWN")
        for root in ROOTS:
            codes = by_root[root]
            _require(isinstance(codes, list) and len(codes) == 2 and len(set(codes)) == 2,
                     f"selection.by_root.{root} must name exactly two distinct contracts")
            for code in codes:
                _validate_code(root, code)
        if record.get("basis") is not None:
            _require(isinstance(record.get("basis"), str), "selection.basis must be a string")
        return dict(record)

    if kind == "quote":
        parse_aware(record.get("recv_ts"), "recv_ts")
        root = record.get("root")
        _require(root in ROOTS, f"unknown root {root!r}")
        _require(record.get("feed") == ROOT_FEED[root],
                 f"{root} quotes must come from feed {ROOT_FEED[root]}, not {record.get('feed')!r}")
        _require(record.get("exchange") == ROOT_EXCHANGE[root],
                 f"{root} quotes must use exchange {ROOT_EXCHANGE[root]}, not {record.get('exchange')!r}")
        _validate_code(root, record.get("code"))
        _require("source_ts" in record, "quote.source_ts is required (may be null)")
        status = record.get("source_time_status")
        _require(status in DECODED_STATUSES or status in UNDECODED_STATUSES,
                 f"unknown source_time_status {status!r}")
        source_ts = record.get("source_ts")
        if source_ts is None:
            _require(status in UNDECODED_STATUSES, "source_ts is null but status claims a decoded clock")
        else:
            parse_aware(source_ts, "source_ts")
            _require(status in DECODED_STATUSES, "source_ts present but status is not a decoded-clock status")
        _require("source_time_raw" in record, "quote.source_time_raw is required (may be null)")
        raw_clock = record.get("source_time_raw")
        if status == "missing":
            _require(raw_clock is None, "status=missing must not carry source_time_raw")
        elif status == "raw_unparsed":
            _require(raw_clock is not None, "status=raw_unparsed requires source_time_raw")
        _validate_levels(record.get("levels"))
        for optional in ("last",):
            if record.get(optional) is not None:
                _optional_float(record.get(optional), f"quote.{optional}")
        for optional in ("volume", "ts_state", "trading_day"):
            if record.get(optional) is not None:
                _require(type(record.get(optional)) is int, f"quote.{optional} must be an integer or null")
        return dict(record)

    if kind == "observation":
        parse_aware(record.get("recv_ts"), "recv_ts")
        feeds = record.get("feeds")
        _require(isinstance(feeds, Mapping) and set(feeds) == set(FEEDS),
                 "observation.feeds must contain exactly shioaji and spf_mdc")
        _require(all(value in FEED_STATES for value in feeds.values()),
                 "observation feed state must be connected, disconnected or unknown")
        books = record.get("books")
        _require(isinstance(books, Mapping) and bool(books),
                 "observation.books must be a non-empty object")
        for code, value in books.items():
            _require(isinstance(code, str) and bool(code), "observation book key must be a contract code")
            _require(value is None or (type(value) is int and value >= 1),
                     "observation book value must be a quote seq or null")
        return dict(record)

    raise CaptureError(f"unknown record kind {kind!r}")


def iter_archive(path: Any) -> Iterator[Dict[str, Any]]:
    """Yield validated raw archive records; fails closed on any inconsistency."""
    archive = Path(path)
    _require(archive.is_file(), f"archive not found: {archive}")
    catalog_by_code: Dict[str, Instrument] = {}
    catalog_feed: Dict[str, str] = {}
    selected_by_root: Optional[Dict[str, Tuple[Instrument, ...]]] = None
    selected_codes: set = set()
    feed_state: Dict[str, str] = {feed: "unknown" for feed in FEEDS}
    quotes: Dict[int, Dict[str, Any]] = {}
    previous_observation: Optional[datetime] = None
    max_event_ts: Optional[datetime] = None
    header_seen = False

    with archive.open("r", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            text = line.rstrip("\r\n")
            if not text.strip():
                raise CaptureError(f"line {line_no}: blank lines are not allowed")
            try:
                record = json.loads(text)
            except json.JSONDecodeError as exc:
                raise CaptureError(f"line {line_no}: invalid JSON: {exc}") from exc
            validated = validate_record(record)
            _require(validated["seq"] == line_no, f"line {line_no}: seq must be contiguous from 1")
            kind = validated["kind"]
            if line_no == 1:
                _require(kind == "header", "archive must start with a header")
                header_seen = True
                yield validated
                continue
            _require(kind != "header", "header may only appear once, at seq 1")

            if kind == "catalog":
                for row in validated["instruments"]:
                    inst = _instrument_from(row)
                    catalog_by_code[inst.code] = inst
                    catalog_feed[inst.code] = validated["feed"]

            elif kind == "selection":
                new_selected: Dict[str, Tuple[Instrument, ...]] = {}
                for root in ROOTS:
                    codes = validated["by_root"][root]
                    insts: List[Instrument] = []
                    for code in codes:
                        inst = catalog_by_code.get(code)
                        _require(inst is not None, f"selection references {code} before catalog metadata")
                        _require(inst.root == root and catalog_feed[code] == ROOT_FEED[root],
                                 f"selection metadata mismatch for {code}")
                        insts.append(inst)
                    _require([inst.month for inst in insts] == sorted(inst.month for inst in insts)
                             and insts[0].month != insts[1].month,
                             f"selection for {root} must be two distinct months in ascending order")
                    new_selected[root] = (insts[0], insts[1])
                selected_by_root = new_selected
                selected_codes = {inst.code for insts in new_selected.values() for inst in insts}

            elif kind == "quote":
                _require(selected_by_root is not None, f"line {line_no}: quote before contract selection")
                _require(validated["code"] in selected_codes,
                         f"line {line_no}: quote for unselected contract {validated['code']!r}")
                _require(feed_state[validated["feed"]] == "connected",
                         f"line {line_no}: quote for feed {validated['feed']!r} that is not connected")
                quotes[validated["seq"]] = validated

            elif kind == "observation":
                _require(selected_by_root is not None, f"line {line_no}: observation before selection")
                expected_codes = {inst.code for insts in selected_by_root.values() for inst in insts}
                _require(set(validated["books"]) == expected_codes,
                         f"line {line_no}: observation books must list exactly the selected contracts")
                obs_ts = parse_aware(validated["recv_ts"], "recv_ts")
                if previous_observation is not None:
                    _require(obs_ts > previous_observation,
                             f"line {line_no}: observation times must be strictly increasing")
                _require(max_event_ts is None or obs_ts >= max_event_ts,
                         f"line {line_no}: observation predates an already recorded event")
                for code, quote_seq in validated["books"].items():
                    if quote_seq is None:
                        continue
                    quote = quotes.get(quote_seq)
                    _require(quote is not None and quote["code"] == code,
                             f"line {line_no}: {code} references missing or wrong quote seq {quote_seq}")
                    _require(parse_aware(quote["recv_ts"], "recv_ts") <= obs_ts,
                             f"line {line_no}: {code} references a quote received after the observation")
                previous_observation = obs_ts

            if kind == "feed":
                feed_state[validated["feed"]] = validated["state"]

            if kind != "header":
                event_ts = parse_aware(validated["recv_ts"], "recv_ts")
                max_event_ts = event_ts if max_event_ts is None else max(max_event_ts, event_ts)

            yield validated

    _require(header_seen, "empty archive")


def load_archive(path: Any) -> List[Dict[str, Any]]:
    return list(iter_archive(path))


# ---------------------------------------------------------------------------
# Archive writer + capture session
# ---------------------------------------------------------------------------
class ArchiveWriter:
    """Exclusive-create append-only writer; never truncates an existing file."""

    def __init__(self, path: Any, *, recorded_at: Any, producer: str, synthetic: bool,
                 note: Optional[str] = None) -> None:
        _require(isinstance(synthetic, bool), "synthetic must be a boolean")
        _require(isinstance(producer, str) and bool(producer), "producer is required")
        recorded = _canonical_ts(recorded_at, "recorded_at")
        self.path = Path(path)
        self._handle = self.path.open("x", encoding="utf-8", newline="\n")
        self._seq = 0
        self._lock = threading.Lock()
        try:
            header: Dict[str, Any] = {"kind": "header", "recorded_at": recorded,
                                      "producer": producer, "synthetic": synthetic}
            if note is not None:
                header["note"] = note
            self.append(header)
        except Exception:
            self._handle.close()
            raise

    def append(self, record: Mapping) -> Dict[str, Any]:
        _require(isinstance(record, Mapping), "record must be a mapping")
        with self._lock:
            candidate = dict(record)
            _require("capture_schema" not in candidate and "seq" not in candidate,
                     "capture_schema/seq are assigned by ArchiveWriter")
            candidate["capture_schema"] = CAPTURE_SCHEMA
            candidate["seq"] = self._seq + 1
            validated = validate_record(candidate)
            try:
                line = json.dumps(validated, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            except (TypeError, ValueError) as exc:
                raise CaptureError(f"record is not finite JSON: {exc}") from exc
            try:
                self._handle.write(line + "\n")
                self._handle.flush()
            except OSError as exc:
                raise CaptureError(f"archive write failed: {exc}") from exc
            self._seq += 1
            return validated

    @property
    def seq(self) -> int:
        return self._seq

    def close(self) -> None:
        if not self._handle.closed:
            self._handle.close()


class CaptureSession:
    """Stateful, read-only capture session over the raw archive.

    A future live adapter (not included) is responsible for login/connection,
    serializing vendor callbacks, choosing the recv clock, and calling
    ``feed``/``catalog``/``select``/normalizer methods/``observe``.  No method
    here opens a socket or starts a thread/process.
    """

    def __init__(self, path: Any, *, recorded_at: Any = None,
                 producer: str = "tw_futures.monitor.readonly_capture/v1",
                 synthetic: bool = False, note: Optional[str] = None) -> None:
        if recorded_at is None:
            recorded_at = datetime.now(TAIPEI)
        self._writer = ArchiveWriter(path, recorded_at=recorded_at, producer=producer,
                                     synthetic=synthetic, note=note)
        self._feed_state: Dict[str, str] = {feed: "unknown" for feed in FEEDS}
        self._catalogs: Dict[str, List[Instrument]] = {}
        self._selected: Optional[Dict[str, Tuple[Instrument, ...]]] = None
        self._last_quotes: Dict[str, Dict[str, Any]] = {}
        self._last_observation: Optional[datetime] = None
        self._max_event_ts: Optional[datetime] = None
        self._closed = False

    def __enter__(self) -> "CaptureSession":
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    def close(self) -> None:
        if not self._closed:
            self._writer.close()
            self._closed = True

    def _ensure_open(self) -> None:
        _require(not self._closed, "capture session is closed")

    def _remember_event(self, record: Mapping) -> None:
        event_ts = parse_aware(record["recv_ts"], "recv_ts")
        if self._max_event_ts is None or event_ts > self._max_event_ts:
            self._max_event_ts = event_ts

    def feed(self, feed: str, state: str, recv_ts: Any, *, vendor_state: Any = None,
             reason: Optional[str] = None) -> Dict[str, Any]:
        self._ensure_open()
        recv = _canonical_ts(recv_ts, "recv_ts")
        record: Dict[str, Any] = {"kind": "feed", "recv_ts": recv, "feed": feed, "state": state}
        if vendor_state is not None:
            record["vendor_state"] = vendor_state
        if reason is not None:
            record["reason"] = reason
        written = self._writer.append(record)
        self._feed_state[feed] = state
        self._remember_event(written)
        return written

    def catalog(self, feed: str, instruments: Iterable[Any], recv_ts: Any) -> Dict[str, Any]:
        self._ensure_open()
        recv = _canonical_ts(recv_ts, "recv_ts")
        rows: List[Dict[str, str]] = []
        for row in instruments:
            inst = _instrument_from(row)
            _require(ROOT_FEED[inst.root] == feed,
                     f"{inst.root} metadata cannot come from feed {feed!r}")
            rows.append(inst.as_dict())
        record = {"kind": "catalog", "recv_ts": recv, "feed": feed, "instruments": rows}
        written = self._writer.append(record)
        self._catalogs[feed] = [_instrument_from(row) for row in rows]
        self._remember_event(written)
        return written

    def select(self, recv_ts: Any, *, now: Any = None) -> Dict[str, Tuple[Instrument, ...]]:
        self._ensure_open()
        recv = _canonical_ts(recv_ts, "recv_ts")
        rows: List[Instrument] = [inst for feed in FEEDS for inst in self._catalogs.get(feed, [])]
        selected = select_active_instruments(rows, now if now is not None else recv)
        record = {
            "kind": "selection",
            "recv_ts": recv,
            "basis": "first two unexpired standard monthly listed contracts per root; "
                     "weeklies, spreads and continuous aliases excluded",
            "by_root": {root: [inst.code for inst in selected[root]] for root in ROOTS},
        }
        written = self._writer.append(record)
        self._selected = selected
        self._remember_event(written)
        return selected

    def _accept_quote(self, normalized: Mapping) -> Dict[str, Any]:
        self._ensure_open()
        _require(self._selected is not None, "quote before contract selection")
        root = normalized["root"]
        code = normalized["code"]
        selected_codes = {inst.code for inst in self._selected[root]}
        _require(code in selected_codes, f"quote for unselected {root} contract {code!r}")
        feed = ROOT_FEED[root]
        _require(self._feed_state[feed] == "connected",
                 f"quote for {root} while feed {feed!r} is {self._feed_state[feed]!r}")
        written = self._writer.append(normalized)
        self._last_quotes[code] = written
        self._remember_event(written)
        return written

    def shioaji_bidask(self, payload: Any, recv_ts: Any, *,
                       naive_offset: Optional[str] = None) -> Dict[str, Any]:
        normalized = normalize_shioaji_bidask(payload, recv_ts=recv_ts, naive_offset=naive_offset)
        return self._accept_quote(normalized)

    def mdc_quote(self, payload: Any, recv_ts: Any, *,
                  source_ts: Optional[Any] = None) -> Dict[str, Any]:
        normalized = normalize_mdc_raw(payload, recv_ts=recv_ts, source_ts=source_ts)
        return self._accept_quote(normalized)

    def observe(self, recv_ts: Any) -> Dict[str, Any]:
        self._ensure_open()
        _require(self._selected is not None, "observation before contract selection")
        obs_ts = parse_aware(recv_ts, "recv_ts")
        if self._last_observation is not None:
            _require(obs_ts > self._last_observation,
                     "observation timestamps must be strictly increasing")
        for quote in self._last_quotes.values():
            _require(parse_aware(quote["recv_ts"], "recv_ts") <= obs_ts,
                     f"observation predates stored quote for {quote['code']}")
        _require(self._max_event_ts is None or obs_ts >= self._max_event_ts,
                 "observation predates an already recorded event")
        books: Dict[str, Optional[int]] = {}
        for root in ROOTS:
            for inst in self._selected[root]:
                last = self._last_quotes.get(inst.code)
                books[inst.code] = last["seq"] if last is not None else None
        record = {"kind": "observation", "recv_ts": obs_ts.isoformat(),
                  "feeds": dict(self._feed_state), "books": books}
        written = self._writer.append(record)
        self._last_observation = obs_ts
        self._max_event_ts = obs_ts
        return written


# ---------------------------------------------------------------------------
# Projection for a future three-product, multi-level replay
# ---------------------------------------------------------------------------
def _copy_levels(levels: Mapping) -> Dict[str, List[List[Any]]]:
    return {"bids": [[float(p), int(s)] for p, s in levels["bids"]],
            "asks": [[float(p), int(s)] for p, s in levels["asks"]]}


def project_archive(records: Iterable[Mapping]) -> Iterator[Dict[str, Any]]:
    """Derive observation frames from a validated raw archive.

    A frame's ``ts`` is the host observation time and is only for ordering.
    Depth is emitted only when the feed is connected at that observation, the
    latest quote has a decoded source timestamp not after the observation, and
    both sides of its book exist.  Otherwise ``depth`` is null with an explicit
    reason; the raw last-known quote is kept separately for diagnosis and must
    never be substituted into replay depth.
    """
    header: Optional[Dict[str, Any]] = None
    catalog_by_code: Dict[str, Instrument] = {}
    active: Optional[Dict[str, Any]] = None
    quotes: Dict[int, Dict[str, Any]] = {}
    # Latest disconnect seq per feed.  A quote that predates a disconnect must
    # not become live depth again merely because ``connected`` was recorded
    # before the next quote arrives.
    disconnect_barrier: Dict[str, int] = {feed: 0 for feed in FEEDS}

    for raw_record in records:
        record = validate_record(raw_record)
        kind = record["kind"]
        if kind == "header":
            _require(header is None, "duplicate header in projection input")
            header = record
        elif kind == "catalog":
            for row in record["instruments"]:
                inst = _instrument_from(row)
                catalog_by_code[inst.code] = inst
        elif kind == "selection":
            selected: Dict[str, Tuple[Instrument, ...]] = {}
            for root in ROOTS:
                insts: List[Instrument] = []
                for code in record["by_root"][root]:
                    inst = catalog_by_code.get(code)
                    _require(inst is not None and inst.root == root,
                             f"projection selection metadata missing for {code}")
                    insts.append(inst)
                selected[root] = (insts[0], insts[1])
            active = {"selected": selected,
                      "meta": {inst.code: inst for insts in selected.values() for inst in insts}}
        elif kind == "feed" and record["state"] == "disconnected":
            disconnect_barrier[record["feed"]] = record["seq"]
        elif kind == "quote":
            quotes[record["seq"]] = record
        elif kind == "observation":
            _require(header is not None, "projection input missing header")
            _require(active is not None, "projection input observation before selection")
            yield _project_frame(record, header, active, quotes, disconnect_barrier)

    _require(header is not None, "projection input has no header")


def _project_frame(observation: Mapping, header: Mapping, active: Mapping,
                   quotes: Mapping, disconnect_barrier: Mapping) -> Dict[str, Any]:
    feeds = observation["feeds"]
    obs_ts = parse_aware(observation["recv_ts"], "recv_ts")
    legs: Dict[str, List[Dict[str, Any]]] = {}
    for root in ROOTS:
        entries: List[Dict[str, Any]] = []
        for inst in active["selected"][root]:
            quote_seq = observation["books"].get(inst.code)
            last = quotes.get(quote_seq) if quote_seq is not None else None
            depth: Optional[Dict[str, Any]] = None
            reason: Optional[str] = None
            feed = ROOT_FEED[root]
            if last is None:
                reason = "no_quote"
            else:
                feed = last["feed"]
                state = feeds[feed]
                if state == "disconnected":
                    reason = "feed_disconnected"
                elif state == "unknown":
                    reason = "feed_state_unknown"
                elif quote_seq < disconnect_barrier[feed]:
                    reason = "quote_before_disconnect"
                elif last["source_ts"] is None:
                    reason = "source_time_unavailable"
                elif parse_aware(last["source_ts"], "source_ts") > parse_aware(last["recv_ts"], "recv_ts"):
                    reason = "source_time_after_receive"
                elif parse_aware(last["source_ts"], "source_ts") > obs_ts:
                    reason = "source_time_after_observation"
                elif not last["levels"]["bids"] or not last["levels"]["asks"]:
                    reason = "empty_or_one_sided_book"
                else:
                    depth = {
                        "source_ts": last["source_ts"],
                        "recv_ts": last["recv_ts"],
                        "source_time_status": last["source_time_status"],
                        "bids": _copy_levels(last["levels"])["bids"],
                        "asks": _copy_levels(last["levels"])["asks"],
                        "last": last.get("last"),
                        "volume": last.get("volume"),
                        "ts_state": last.get("ts_state"),
                    }
            entry: Dict[str, Any] = {
                "root": root, "code": inst.code, "month": inst.month, "expiry": inst.expiry,
                "feed": feed, "exchange": ROOT_EXCHANGE[root], "quote_seq": quote_seq,
                "depth": depth, "depth_unavailable_reason": reason,
            }
            if depth is None and last is not None:
                entry["last_known_quote"] = {
                    "seq": quote_seq, "recv_ts": last["recv_ts"],
                    "source_ts": last["source_ts"],
                    "source_time_status": last["source_time_status"],
                    "source_time_raw": last.get("source_time_raw"),
                    "levels": _copy_levels(last["levels"]),
                    "last": last.get("last"), "volume": last.get("volume"),
                    "ts_state": last.get("ts_state"),
                }
            entries.append(entry)
        legs[root] = entries
    return {
        "projection_schema": PROJECTION_SCHEMA,
        "capture_schema": CAPTURE_SCHEMA,
        "capture_synthetic": bool(header["synthetic"]),
        "observation_seq": observation["seq"],
        "ts": observation["recv_ts"],
        "time_basis": "host_receive_observation",
        "feed_state": dict(feeds),
        "sources": {root: {"feed": ROOT_FEED[root], "exchange": ROOT_EXCHANGE[root]}
                    for root in ROOTS},
        "legs": legs,
        "replay_notice": (
            "Vendor real-time snapshots, not exchange historical depth. A future three-product "
            "multi-level replay adapter must read depth.source_ts, skip null depth and never use "
            "the observation ts or last_known_quote as a fresh exchange timestamp."
        ),
    }


__all__ = [
    "CAPTURE_SCHEMA", "PROJECTION_SCHEMA", "FEEDS", "ROOTS", "ROOT_FEED", "ROOT_EXCHANGE",
    "SOURCE_MAP", "DECODED_STATUSES", "UNDECODED_STATUSES", "TAIPEI", "CaptureError",
    "Instrument", "ArchiveWriter", "CaptureSession",
    "parse_aware", "select_active_instruments", "normalize_mdc_raw", "normalize_shioaji_bidask",
    "validate_record", "iter_archive", "load_archive", "project_archive",
]
