#!/usr/bin/env python3
"""Publish a market-data-only snapshot for the existing static dashboard server."""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
TAIPEI = timezone(timedelta(hours=8))
SOURCE = BASE / 'data/sgx/spread_monitor.csv'
TARGET = BASE / 'reports/sgx/dashboard_history.json'
CALENDAR = BASE / 'data/market_trading_dates.csv'


def wall_time(value):
    dt = datetime.fromisoformat(value)
    return dt.astimezone(TAIPEI).replace(tzinfo=None) if dt.tzinfo else dt


def atomic_text(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                     prefix=f'.{path.name}.', delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(text)
            f.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def gap_ranges(seen, now, trading_days):
    """List absent shared-session minutes, excluding the current/incomplete minute."""
    step = timedelta(minutes=1)
    end = now.replace(second=0, microsecond=0) - step
    t = (now - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    calendar_end = max(trading_days, default=date.min)
    ranges = []
    while t <= end:
        minute = t.hour * 60 + t.minute
        owner = (t - timedelta(days=1)).date() if minute < 300 else t.date()
        market_day = (owner in trading_days if owner <= calendar_end
                      else owner.weekday() < 5)
        if market_day and (minute < 300 or 525 <= minute <= 825 or minute >= 900) and t not in seen:
            if ranges and ranges[-1][1] + step == t:
                ranges[-1][1] = t
            else:
                ranges.append([t, t])
        t += step
    return [[t.strftime('%m/%d %H:%M') for t in pair] for pair in ranges]


def snapshot(path: Path, now: datetime, trading_days=frozenset()) -> dict:
    now = wall_time(now.isoformat())
    cut = now - timedelta(days=14)
    text = path.read_bytes().decode('utf-8-sig')
    # The producer is append-only in normal operation. Ignore a concurrent partial row.
    text = text[:text.rfind('\n') + 1]
    reader = csv.DictReader(io.StringIO(text))
    required = {'ts', 'txf_code', 'txf_mid', 'twn_sym', 'twn_price', 'twn_source', 'twn_est', 'usdtwd'}
    if not required.issubset(reader.fieldnames or []):
        raise ValueError('unexpected monitor CSV schema')
    buckets = {}
    seen = set()
    latest = None
    for row in reader:
        try:
            dt = wall_time(row['ts'])
            if not cut <= dt <= now + timedelta(seconds=5):
                continue
            prices = {key: float(row[key]) for key in ('txf_mid', 'twn_price', 'usdtwd')}
            if not all(math.isfinite(v) and v > 0 for v in prices.values()):
                continue
            rec = {**prices, 'ts': dt.isoformat(timespec='seconds'),
                   'txf_code': row['txf_code'], 'twn_sym': row['twn_sym'],
                   'twn_source': row['twn_source'],
                   'twn_est': row['twn_est'].lower() != 'false'}
            for key in ('spread', 'z'):
                v = float(row[key]) if row.get(key) else None
                rec[key] = v if v is not None and math.isfinite(v) else None
        except (AttributeError, TypeError, ValueError):
            continue
        if latest is None or rec['ts'] >= latest['ts']:
            latest = rec
        if rec['twn_est'] or rec['twn_source'] != 'mdc' or not rec['txf_code'] or not rec['twn_sym']:
            continue
        seen.add(dt.replace(second=0, microsecond=0))
        bucket = dt.replace(minute=dt.minute // 5 * 5, second=0, microsecond=0)
        epoch = int(bucket.replace(tzinfo=timezone.utc).timestamp())  # Taipei wall-clock axis
        if epoch not in buckets or rec['ts'] >= buckets[epoch]['ts']:
            buckets[epoch] = {'time': epoch, **rec}
    return {'latest': latest, 'bars': [buckets[t] for t in sorted(buckets)],
            'gaps': gap_ranges(seen, now, trading_days)}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--watch', action='store_true')
    args = ap.parse_args()
    if args.watch and os.name == 'nt':
        import msvcrt

        # Dashboard startup is also used during recovery; do not spawn duplicate publishers.
        lock = (SOURCE.parent / 'dashboard_publisher.lock').open('a+b')
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            print('Dashboard history publisher already running')
            lock.close()
            return 0
    last = None
    while True:
        try:
            stat = SOURCE.stat()
            now = datetime.now(TAIPEI)
            version = (stat.st_mtime_ns, stat.st_size, now.replace(second=0, microsecond=0))
            if version != last or not TARGET.exists():
                trading_days = set()
                if CALENDAR.exists():
                    with CALENDAR.open(encoding='utf-8-sig', newline='') as f:
                        trading_days = {date.fromisoformat(row['date']) for row in csv.DictReader(f)}
                result = snapshot(SOURCE, now, trading_days)
                if not result['bars']:
                    raise ValueError('monitor CSV has no usable recent pairs')
                atomic_text(TARGET, json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(',', ':')))
                last = version
                if not args.watch:
                    print(f'Published {len(result["bars"])} bars; latest {result["latest"]["ts"]}')
        except (OSError, ValueError) as exc:
            print(f'Dashboard history not updated: {exc}', file=sys.stderr, flush=True)
            if not args.watch:
                return 1
        if not args.watch:
            return 0
        time.sleep(5)


if __name__ == '__main__':
    raise SystemExit(main())
