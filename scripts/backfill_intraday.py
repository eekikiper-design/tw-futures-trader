#!/usr/bin/env python3
"""回補 1 分K 到 data/intraday/{name}_1min.csv（30 天分段）。"""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
import shioaji as sj


CONTRACTS = [  # (Shioaji 契約碼, 輸出名稱)
    # basis：現貨 + 期貨
    ("2330", "2330_spot"), ("CDFR1", "2330_fut"),
    ("2454", "2454_spot"), ("DVFR1", "2454_fut"),
    ("2317", "2317_spot"), ("DHFR1", "2317_fut"),
    ("2382", "2382_spot"), ("DKFR1", "2382_fut"),
    ("2882", "2882_spot"), ("CKFR1", "2882_fut"),
    ("2881", "2881_spot"), ("CEFR1", "2881_fut"),
    ("1101", "1101_spot"), ("DFFR1", "1101_fut"),
    ("2002", "2002_spot"), ("CBFR1", "2002_fut"),
    # pairs 額外期貨
    ("DYFR1", "1102_fut"), ("FBFR1", "2006_fut"),
]


def fetch_chunk(api, contract, start, end):
    kb = api.kbars(contract=contract, start=start, end=end)
    return pd.DataFrame({"time": pd.to_datetime(kb.ts), "close": kb.Close})


def main(start: str = "2024-01-01", end: str = "2026-11-19") -> int:
    load_dotenv(".env")
    api = sj.Shioaji()
    api.login(api_key=os.environ["SJ_API_KEY"].strip(), secret_key=os.environ["SJ_SEC_KEY"].strip())
    out_dir = Path("data/intraday"); out_dir.mkdir(parents=True, exist_ok=True)
    dates = pd.date_range(start, end, freq="29D")
    chunks = list(zip(dates, dates[1:].append(pd.DatetimeIndex([pd.Timestamp(end)]))))
    for code, name in CONTRACTS:
        c = api.contracts.get(code)
        if c is None:
            print(f"{name}: 契約 {code} 找不到，跳過")
            continue
        frames = []
        for s, e in chunks:
            try:
                frames.append(fetch_chunk(api, c, s.strftime("%Y-%m-%d"), e.strftime("%Y-%m-%d")))
            except Exception as ex:
                print(f"{name} {s.date()}~{e.date()}: {str(ex)[:60]}")
        if frames:
            df = pd.concat(frames).drop_duplicates("time").sort_values("time")
            df.to_csv(out_dir / f"{name}_1min.csv", index=False, encoding="utf-8")
            print(f"{name}: {len(df)} 根，{df.time.min()} ~ {df.time.max()}")
    api.logout()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
