#!/usr/bin/env python3
"""抓取 TAIFEX 個股期貨保證金一覽表（openapi）。"""

from __future__ import annotations

import argparse
import json
import urllib.request
from datetime import date, datetime
from pathlib import Path

import pandas as pd

URL = "https://openapi.taifex.com.tw/v1/SingleStockFuturesMargining"


def parse_rate(value: str) -> float:
    return float(str(value).replace("%", "").strip()) / 100.0


def fetch() -> list[dict]:
    req = urllib.request.Request(URL, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def normalize(rows: list[dict]) -> pd.DataFrame:
    out = []
    for r in rows:
        out.append({
            "contract": r.get("Contract", ""),
            "underlying_code": r.get("UnderlyingSecurityCode", ""),
            "name": r.get("ContractName", ""),
            "underlying_name": r.get("UnderlyingOfSingleStockFutures", ""),
            "group_level": r.get("GroupLevel", ""),
            "clearing_rate": parse_rate(r.get("ClearingMarginRate", "0%")),
            "maintenance_rate": parse_rate(r.get("MaintenanceMarginRate", "0%")),
            "initial_rate": parse_rate(r.get("InitialMarginRate", "0%")),
            "date": r.get("Date", ""),
        })
    return pd.DataFrame(out)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="data/margin")
    args = parser.parse_args()
    rows = fetch()
    frame = normalize(rows)
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out / "stock_margining.csv", index=False, encoding="utf-8")
    meta = {"fetched_at": datetime.now().astimezone().isoformat(timespec="seconds"), "date": str(frame.date.max()), "count": int(len(frame))}
    (out / "latest.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {len(frame)} rows to {out}/stock_margining.csv (date={meta['date']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
