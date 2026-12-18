"""Offline-only CLI for the TXF/TWN/MTWN read-only raw quote capture.

Subcommands:
  simulate-fixture  feed a synthetic vendor-callback fixture through the real
                    normalizers + CaptureSession and write a raw archive
  validate          strict archive validation + summary
  project           derive observation frames for a future three-product,
                    multi-level replay (never the legacy exchange-depth schema)

There is deliberately no live command: real capture still needs an approved
adapter and credentials for Shioaji (TXF) and SPF MDC (TWN/MTWN).  Nothing in
this script opens a socket, imports a broker SDK, or starts a background
process.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tw_futures.monitor.readonly_capture import (  # noqa: E402
    CAPTURE_SCHEMA, FEEDS, PROJECTION_SCHEMA, ROOTS, CaptureError, CaptureSession,
    iter_archive, project_archive,
)

FIXTURE_SCHEMA = "tw_futures_readonly_synthetic_feed/v1"


def simulate_fixture(fixture_path: Any, output_path: Any) -> Dict[str, Any]:
    """Drive CaptureSession from a fixture that explicitly declares itself synthetic."""
    fixture = json.loads(Path(fixture_path).read_text(encoding="utf-8"))
    if not isinstance(fixture, dict):
        raise CaptureError("fixture must be a JSON object")
    if fixture.get("fixture_schema") != FIXTURE_SCHEMA:
        raise CaptureError(f"fixture_schema must be {FIXTURE_SCHEMA!r}")
    if fixture.get("synthetic") is not True:
        raise CaptureError("only fixtures with synthetic=true may be simulated")
    events = fixture.get("events")
    if not isinstance(events, list) or not events:
        raise CaptureError("fixture.events must be a non-empty list")
    recorded_at = fixture.get("capture_start") or events[0].get("at")
    session = CaptureSession(output_path, recorded_at=recorded_at, synthetic=True,
                             note=fixture.get("note"), producer="tests.readonly_capture_fixture")
    with session:
        for index, event in enumerate(events):
            if not isinstance(event, dict):
                raise CaptureError(f"fixture event {index} must be an object")
            at = event.get("at")
            kind = event.get("type")
            try:
                if kind == "feed":
                    session.feed(event["feed"], event["state"], at,
                                 vendor_state=event.get("vendor_state"), reason=event.get("reason"))
                elif kind == "catalog":
                    session.catalog(event["feed"], event["instruments"], at)
                elif kind == "select":
                    session.select(at)
                elif kind == "observe":
                    session.observe(at)
                elif kind == "shioaji_bidask":
                    session.shioaji_bidask(event["payload"], at, naive_offset=event.get("naive_offset"))
                elif kind == "mdc_quote":
                    session.mdc_quote(event["payload"], at, source_ts=event.get("source_ts"))
                else:
                    raise CaptureError(f"unknown fixture event type {kind!r}")
            except CaptureError as exc:
                raise CaptureError(f"fixture event {index} ({kind}): {exc}") from exc
    return summarize_archive(output_path)


def summarize_archive(path: Any) -> Dict[str, Any]:
    counts = {root: 0 for root in ROOTS}
    observations = 0
    records = 0
    feed_events = 0
    header: Optional[Dict[str, Any]] = None
    feed_state: Dict[str, str] = {feed: "unknown" for feed in FEEDS}
    selection: Optional[Dict[str, list]] = None
    for record in iter_archive(path):
        records += 1
        if record["kind"] == "header":
            header = record
        elif record["kind"] == "quote":
            counts[record["root"]] += 1
        elif record["kind"] == "observation":
            observations += 1
        elif record["kind"] == "feed":
            feed_events += 1
            feed_state[record["feed"]] = record["state"]
        elif record["kind"] == "selection":
            selection = {root: list(record["by_root"][root]) for root in ROOTS}
    if header is None:
        raise CaptureError("archive has no header")
    return {
        "valid": True,
        "capture_schema": CAPTURE_SCHEMA,
        "synthetic": header["synthetic"],
        "records": records,
        "selection": selection,
        "quotes_by_root": counts,
        "observations": observations,
        "feed_events": feed_events,
        "feed_state_at_end": feed_state,
    }


def project_to_stream(archive: Any, output: Any) -> Dict[str, Any]:
    """Write projection frames as JSONL to an exclusive-create file or stdout."""
    depth_available = {root: 0 for root in ROOTS}
    unavailable: Dict[str, int] = {}
    frames = 0
    handle = None
    try:
        if output is not None:
            handle = open(output, "x", encoding="utf-8", newline="\n")
        for frame in project_archive(iter_archive(archive)):
            line = json.dumps(frame, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            if handle is None:
                print(line)
            else:
                handle.write(line + "\n")
            frames += 1
            for root in ROOTS:
                for leg in frame["legs"][root]:
                    if leg["depth"] is not None:
                        depth_available[root] += 1
                    else:
                        reason = leg["depth_unavailable_reason"]
                        unavailable[reason] = unavailable.get(reason, 0) + 1
        if handle is not None:
            handle.flush()
    finally:
        if handle is not None:
            handle.close()
    return {"projection_schema": PROJECTION_SCHEMA, "frames": frames,
            "depth_available_by_root": depth_available,
            "depth_unavailable_reasons": unavailable}


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    simulate = sub.add_parser("simulate-fixture", help="synthetic vendor callbacks -> raw archive")
    simulate.add_argument("fixture", type=Path)
    simulate.add_argument("archive", type=Path)

    validate = sub.add_parser("validate", help="validate a raw archive and print a summary")
    validate.add_argument("archive", type=Path)

    project = sub.add_parser("project", help="derive observation frames (new projection schema only)")
    project.add_argument("archive", type=Path)
    project.add_argument("--output", type=Path, default=None,
                         help="write JSONL here (refuses to overwrite); default stdout")

    args = parser.parse_args(argv)
    try:
        if args.command == "simulate-fixture":
            print(json.dumps(simulate_fixture(args.fixture, args.archive), ensure_ascii=False, indent=2))
        elif args.command == "validate":
            print(json.dumps(summarize_archive(args.archive), ensure_ascii=False, indent=2))
        elif args.command == "project":
            summary = project_to_stream(args.archive, args.output)
            if args.output is not None:
                print(json.dumps(summary, ensure_ascii=False, indent=2))
        else:  # pragma: no cover - argparse enforces choices
            parser.error(f"unknown command {args.command!r}")
    except (CaptureError, OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        parser.exit(2, f"capture command failed: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
