#!/usr/bin/env python3
"""建 point-in-time 除權息表：每檔 as-of 股票，記錄公告日/除息日/除權日/現金股利/股票股利。"""

from __future__ import annotations

import json
import os
import time
import urllib.request
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv


def fetch_dividends(sid: str, token: str, start: str = "2015-01-01", end: str = "2026-12-31") -> list[dict]:
    url = f"https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockDividend&data_id={sid}&start_date={start}&end_date={end}&token={token}"
    with urllib.request.urlopen(url, timeout=30) as r:
        p = json.load(r)
    return p.get("data", [])


def main() -> int:
    load_dotenv(".env")
    token = os.environ.get("FINMIND_TOKEN", "")
    universe = pd.read_csv("data/asof/universe.csv", dtype={"symbol": str})["symbol"].tolist()
    rows = []
    ok = 0
    for i, sid in enumerate(universe, 1):
        try:
            d = fetch_dividends(sid, token)
        except Exception:
            continue
        ok += 1
        for r in d:
            cash_ex = str(r.get("CashExDividendTradingDate", "") or "").strip()
            stock_ex = str(r.get("StockExDividendTradingDate", "") or "").strip()
            if len(cash_ex) < 8 and len(stock_ex) < 8:
                continue
            rows.append({
                "stock_id": sid,
                "year": r.get("year", ""),
                "announcement_date": r.get("AnnouncementDate", ""),
                "ex_date_cash": cash_ex,
                "ex_date_stock": stock_ex,
                "cash_dividend": float(r.get("CashEarningsDistribution", 0.0) or 0.0),
                "stock_dividend": float(r.get("StockEarningsDistribution", 0.0) or 0.0),
            })
        if i % 40 == 0:
            print(f"progress {i}/{len(universe)} rows={len(rows)}")
        time.sleep(0.25)
    df = pd.DataFrame(rows)
    out = Path("data/contract_adj/point_in_time_dividends.csv")
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False, encoding="utf-8")
    print(f"done: stocks_fetched={ok} events={len(df)} symbols_with_events={df.stock_id.nunique()}")
    print(f"announcement range: {df.announcement_date.min()} ~ {df.announcement_date.max()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
