#!/usr/bin/env python3
"""從 raw TAIFEX 資料重建小型個股期貨的掛牌日（point-in-time universe）。"""

from __future__ import annotations

import csv
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd


def mini_codes() -> dict[str, str]:
    m = pd.read_csv("data/margin/stock_margining.csv", dtype={"underlying_code": str, "contract": str})
    mini = m[m["name"].str.contains("小型", na=False)]
    return {str(r.contract): str(r.underlying_code) for r in mini.itertuples()}


def scan() -> dict[str, list[str]]:
    codes = mini_codes()
    seen: dict[str, list[str]] = defaultdict(list)
    for sub in ("raw", "raw_history"):
        for p in sorted(Path(f"data/taifex/{sub}").glob("futures_*.csv")):
            with open(p, encoding="big5", errors="ignore", newline="") as f:
                rd = csv.reader(f)
                next(rd, None)  # header
                for row in rd:
                    if len(row) < 2:
                        continue
                    code = row[1].strip()
                    if code in codes:
                        seen[code].append(row[0].strip().replace("/", "-"))
    out = {}
    for code, dates in seen.items():
        ds = sorted(dates)
        out[codes[code]] = (code, ds[0], ds[-1])
    return out


def main() -> int:
    listing = scan()
    rows = [{"underlying_code": u, "contract": c, "first_date": f, "last_date": l} for u, (c, f, l) in listing.items()]
    df = pd.DataFrame(rows).sort_values("first_date")
    df.to_csv("data/taifex/mini_listing.csv", index=False, encoding="utf-8")
    print(f"mini listing reconstructed: {len(df)} contracts")
    print(df.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
