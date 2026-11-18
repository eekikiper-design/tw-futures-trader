#!/usr/bin/env python3
"""下載 TAIFEX 期貨每日行情（官方 CSV，Big5）。"""

from __future__ import annotations

import argparse
import time
import urllib.parse
import urllib.request
from calendar import monthrange
from datetime import date
from pathlib import Path

URL = "https://www.taifex.com.tw/cht/3/futDataDown"


def months(start: date, end: date):
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        first = date(y, m, 1)
        last = date(y, m, monthrange(y, m)[1])
        yield max(first, start), min(last, end)
        if m == 12:
            y, m = y + 1, 1
        else:
            m += 1


def download(a: date, b: date, out: Path, force: bool = False) -> None:
    if out.exists() and out.stat().st_size > 1000 and not force:
        print("skip", out.name, out.stat().st_size)
        return
    if force and out.exists():
        out.unlink()
    data = urllib.parse.urlencode({
        "down_type": "1",
        "queryStartDate": a.strftime("%Y/%m/%d"),
        "queryEndDate": b.strftime("%Y/%m/%d"),
        "commodity_id": "all",
        "commodity_id2": "all",
    }).encode()
    request = urllib.request.Request(URL, data=data, method="POST")
    with urllib.request.urlopen(request, timeout=180) as response:
        payload = response.read()
    out.write_bytes(payload)
    print(a, b, len(payload), out)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2024-01-01")
    parser.add_argument("--end", default="2024-12-31")
    parser.add_argument("--out", default="data/taifex/raw")
    parser.add_argument("--force", action="store_true", help="重新下載已存在的月份檔")
    args = parser.parse_args()
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    for a, b in months(date.fromisoformat(args.start), date.fromisoformat(args.end)):
        path = out / f"futures_{a.strftime('%Y%m')}.csv"
        try:
            download(a, b, path, force=args.force)
        except Exception as exc:
            print("ERROR", a, b, exc)
        time.sleep(1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
