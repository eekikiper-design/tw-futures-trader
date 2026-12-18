#!/usr/bin/env python3
"""Publish exchange trade closes for the two verified 2026-12-17 dashboard gaps.

These are retrospective observations, not replacements for the monitor's quotes,
signals, or positions. The 2026-12-18 evening gaps are deliberately excluded.
"""

from __future__ import annotations

import csv
import io
import json
import math
import urllib.request
import zipfile
from datetime import datetime

if __package__:
    from .publish_dashboard_history import BASE, TAIPEI, atomic_text
else:
    from publish_dashboard_history import BASE, TAIPEI, atomic_text

TARGET = BASE / "reports/sgx/dashboard_backfill.json"
TXF_URL = "https://www.taifex.com.tw/file/taifex/Dailydownload/DailydownloadCSV/Daily_2026_12_18.zip"
TWN_URL = "https://links.sgx.com/1.0.0/derivatives-historical/6357/WEBPXTICK_DT.zip"
TRADE_DATE = "20261217"  # Physical date in each tick row, not TAIFEX archive/session date.
MINUTES = ("1749", "1750")


def fetch_archive(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def extract_closes(archive: bytes, leg: str) -> dict[str, tuple[float, int]]:
    """Return minute-start -> (last trade price, execution record count)."""
    member = {
        "txf": "Daily_2026_12_18.csv",
        "twn": "WEBPXTICK_DT-20261217.csv",
    }[leg]
    closes: dict[str, tuple[str, float]] = {}
    counts = dict.fromkeys(MINUTES, 0)
    with zipfile.ZipFile(io.BytesIO(archive)) as zf, zf.open(member) as raw:
        # Only ASCII data fields are inspected; the TAIFEX header is not ASCII.
        rows = csv.reader(io.TextIOWrapper(raw, encoding="latin-1", newline=""))
        for row in rows:
            if leg == "txf":
                if (
                    len(row) < 5
                    or row[0] != TRADE_DATE
                    or row[1].strip() != "TX"
                    or row[2].strip() != "202701"
                ):
                    continue
                tick_time, raw_price = row[3:5]
            else:
                if (
                    len(row) < 10
                    or row[0:4] != ["TWN", "F", "Z", "2026"]
                    or row[5] != TRADE_DATE
                    or row[8] != "T"
                ):
                    continue
                tick_time, raw_price = row[6:8]
            minute = tick_time[:4]
            if minute not in counts or len(tick_time) != 6 or not tick_time.isascii() or not tick_time.isdigit():
                continue
            if int(tick_time[4:]) >= 60:
                continue
            price = float(raw_price)
            if not math.isfinite(price) or price <= 0:
                raise ValueError(f"invalid {leg} trade price in {TRADE_DATE} {minute}")
            counts[minute] += 1
            # Prefer the latest exchange time. Preserve file order within one second.
            if minute not in closes or tick_time >= closes[minute][0]:
                closes[minute] = (tick_time, price)
    return {minute: (price, counts[minute]) for minute, (_, price) in closes.items()}


def snapshot(txf_archive: bytes, twn_archive: bytes) -> dict:
    txf = extract_closes(txf_archive, "txf")
    twn = extract_closes(twn_archive, "twn")
    bars = []
    for minute in MINUTES:
        if minute not in txf or minute not in twn:
            raise ValueError(f"missing paired exchange trades for {TRADE_DATE} {minute}")
        ts = datetime.strptime(TRADE_DATE + minute, "%Y%m%d%H%M").replace(tzinfo=TAIPEI)
        bars.append({
            "ts": ts.isoformat(timespec="seconds"),
            "txf_close": txf[minute][0],
            "twn_close": twn[minute][0],
            "txf_trade_records": txf[minute][1],
            "twn_trade_records": twn[minute][1],
        })
    return {
        "schema_version": 1,
        "kind": "official_trade_close",
        "timezone": "Asia/Taipei",
        "minute_label": "start",
        "sources": {
            "txf": {"url": TXF_URL, "contract": "TXFA7"},
            "twn": {"url": TWN_URL, "contract": "TWN.2612"},
        },
        "bars": bars,
    }


def main() -> int:
    try:
        result = snapshot(fetch_archive(TXF_URL), fetch_archive(TWN_URL))
        atomic_text(TARGET, json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n")
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        print(f"Dashboard trade backfill not updated: {exc}")
        return 1
    print(f"Published {len(result['bars'])} official trade-close pairs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
