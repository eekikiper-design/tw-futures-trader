"""Live read-only capture adapters: Shioaji TXF + SPF MDC TWN/MTWN -> CaptureSession.

These adapters only SUBSCRIBE and ARCHIVE.  They never place orders, never
mutate the running monitor's state, and never decode the unverified MDC clock.
The Shioaji bidask and MDC quotation payloads are passed verbatim to the
normalizers in ``readonly_capture``, so vendor clock fields are kept raw.
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from typing import Any, Callable

from .readonly_capture import CaptureSession

# The running monitor already assumes Shioaji naive datetimes are +08:00; the
# adapter must declare the same offset explicitly instead of silently guessing.
TAIPEI_OFFSET = "+08:00"


def now_aware() -> datetime:
    """Receive clock: the moment this host dequeues a vendor callback."""
    return datetime.now(timezone.utc).astimezone()


def attach_shioaji_txf(session: CaptureSession, api: Any, *,
                       naive_offset: str = TAIPEI_OFFSET) -> None:
    """Register a Shioaji ``on_bidask_fop_v1`` callback that archives TXF depth.

    ``api`` must be an already-logged-in Shioaji instance.  The callback never
    raises: a malformed tick is reported and dropped so archive capture cannot
    take the monitor down.
    """
    @api.on_bidask_fop_v1()
    def _on_fop(bidask: Any) -> None:
        try:
            # Shioaji may hand back numpy scalars; the normalizer requires plain
            # Python int/float, so materialize the levels here.
            payload = {
                "code": bidask.code,
                "datetime": bidask.datetime,
                "simtrade": bool(getattr(bidask, "simtrade", False)),
                "bid_price": [float(x) for x in bidask.bid_price],
                "ask_price": [float(x) for x in bidask.ask_price],
                "bid_volume": [int(x) for x in bidask.bid_volume],
                "ask_volume": [int(x) for x in bidask.ask_volume],
            }
            session.shioaji_bidask(payload, now_aware(), naive_offset=naive_offset)
        except Exception as exc:  # noqa: BLE001
            print(f"[capture] shioaji: {type(exc).__name__}: {exc}", file=sys.stderr)


def _as_text(value: Any) -> str:
    return value.decode() if isinstance(value, bytes) else str(value)


def mdc_quotation_dict(quotation: Any) -> dict:
    """Convert a ctypes ``MdcsQuotation`` (pointer or value) to the raw dict shape.

    ``normalize_mdc_raw`` reads ``Exchange``/``Commodity`` plus the ``Basic``,
    ``Deal`` and ``Depth`` sub-structs by their C field names.  ``Depth.Date``
    and ``Depth.Time`` are kept verbatim (still unverified format/zone).
    """
    q = quotation.contents if hasattr(quotation, "contents") else quotation
    out: dict[str, Any] = {"Exchange": _as_text(q.Exchange), "Commodity": _as_text(q.Commodity)}
    if q.Basic:
        b = q.Basic.contents
        out["Basic"] = {"TsState": b.TsState, "TradingDay": b.TradingDay}
    if q.Deal:
        d = q.Deal.contents
        out["Deal"] = {"LastPrice": d.LastPrice, "Volume": d.Volume}
    if q.Depth:
        dep = q.Depth.contents
        depth: dict[str, Any] = {"Date": dep.Date, "Time": dep.Time}
        for n in range(1, 21):
            depth[f"BidPrice{n}"] = getattr(dep, f"BidPrice{n}")
            depth[f"AskPrice{n}"] = getattr(dep, f"AskPrice{n}")
            depth[f"BidVolume{n}"] = getattr(dep, f"BidVolume{n}")
            depth[f"AskVolume{n}"] = getattr(dep, f"AskVolume{n}")
        out["Depth"] = depth
    return out


def make_mdc_quotation_callback(session: CaptureSession) -> Callable[..., None]:
    """Build an MDC ``quotation_change`` callback (connection_id, ptr, state).

    ``quotation`` is ``POINTER(MdcsQuotation)``; the low bits of ``state``
    signal that a fresh quotation is present (same convention as the running
    ``spf-twn/twn_quote.py`` bridge).  The raw struct is converted to a dict and
    archived via ``mdc_quote``.  The unverified MDC clock is passed as
    ``source_ts=None`` so it stays ``raw_unparsed``, never a fabricated exchange
    timestamp.
    """
    def _on_quotation(connection_id: int, quotation: Any, state: int) -> None:
        if state & 0x3:
            try:
                session.mdc_quote(mdc_quotation_dict(quotation[0]), now_aware(), source_ts=None)
            except Exception as exc:  # noqa: BLE001
                print(f"[capture] mdc: {type(exc).__name__}: {exc}", file=sys.stderr)

    return _on_quotation
