#!/usr/bin/env python3
"""下載 SGX 富台指（TWN）tick 資料，聚合成分鐘級 OHLC。

用法：
  python scripts/fetch_twn_minute.py --start 2026-11-20 --end 2026-11-25
  python scripts/fetch_twn_minute.py --date 2026-11-25

輸出：data/sgx/twn_minute.csv（累積 append）
"""

from __future__ import annotations

import argparse
import io
import zipfile
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import requests

OUT = Path("data/sgx/twn_minute.csv")


def date_to_index(date: str) -> int:
    """2021-01-01 = 4803，每交易日 +1。"""
    start = datetime(2021, 1, 1)
    end = datetime.strptime(date, "%Y-%m-%d")
    dd = (end - start).days
    wd = sum(1 for i in range(dd) if (start + timedelta(days=i)).weekday() < 5)
    return 4803 + wd if end >= start else 4803 - wd


def fetch_day(date: str) -> list[tuple]:
    """下載一天的 tick，回傳 [(datetime, price, volume)]。"""
    idx = date_to_index(date)
    url = f"https://links.sgx.com/1.0.0/derivatives-historical/{idx}/WEBPXTICK_DT.zip"
    r = requests.get(url, timeout=180)
    if r.status_code != 200 or len(r.content) < 1000:
        print(f"  {date}: 下載失敗 HTTP {r.status_code}")
        return []
    z = zipfile.ZipFile(io.BytesIO(r.content))
    name = z.namelist()[0]
    rows = []
    d = datetime.strptime(date, "%Y-%m-%d").date()
    for line in z.read(name).decode("latin-1", errors="ignore").splitlines():
        f = line.split(",")
        if len(f) < 10 or "TWN" not in f[0]:
            continue
        try:
            t = f[6]  # HHMMSS
            hh, mm, ss = int(t[0:2]), int(t[2:4]), int(t[4:6])
            price = float(f[7])
            vol = int(f[9]) if f[9].strip() else 0
            ts = datetime(d.year, d.month, d.day, hh, mm, ss)
            rows.append((ts, price, vol))
        except (ValueError, IndexError):
            continue
    return rows


def aggregate(rows: list[tuple]) -> list[tuple]:
    """聚合成分鐘 OHLC。"""
    buckets = defaultdict(list)
    for ts, price, vol in rows:
        key = ts.replace(second=0)
        buckets[key].append((price, vol))
    out = []
    for key in sorted(buckets):
        prices = [p for p, _ in buckets[key]]
        vols = [v for _, v in buckets[key]]
        out.append((key, min(prices), max(prices), prices[0], prices[-1], sum(vols)))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=None)
    ap.add_argument("--end", default=None)
    ap.add_argument("--date", nargs="+", default=None)
    args = ap.parse_args()

    dates = []
    if args.date:
        dates = args.date
    elif args.start and args.end:
        s = datetime.strptime(args.start, "%Y-%m-%d")
        e = datetime.strptime(args.end, "%Y-%m-%d")
        dates = [(s + timedelta(days=i)).strftime("%Y-%m-%d")
                 for i in range((e - s).days + 1)
                 if (s + timedelta(days=i)).weekday() < 5]
    else:
        print("請給 --date 或 --start/--end")
        return 1

    OUT.parent.mkdir(parents=True, exist_ok=True)
    first = not OUT.exists()
    with open(OUT, "a", encoding="utf-8") as fh:
        if first:
            fh.write("ts,open,high,low,close,volume\n")
        for date in dates:
            print(f"下載 {date} ...")
            rows = fetch_day(date)
            if not rows:
                continue
            bars = aggregate(rows)
            for ts, o, h, l, c, v in bars:
                fh.write(f"{ts.strftime('%Y-%m-%d %H:%M:%S')},{o},{h},{l},{c},{v}\n")
            print(f"  {date}: {len(rows)} 筆 tick → {len(bars)} 根分鐘")
    print(f"\n完成，寫入 {OUT}，目前共 {sum(1 for _ in open(OUT))-1} 根分鐘")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
