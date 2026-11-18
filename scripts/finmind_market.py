#!/usr/bin/env python3
"""TAIEX 與 MTX 期貨歷史市場資料（含近月契約 roll）。"""

from __future__ import annotations

import argparse
from datetime import date

import calendar
import json
import os
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

BASE = "https://api.finmindtrade.com/api/v4/data"


def load_token() -> str:
    try:
        from dotenv import load_dotenv
        load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    except ImportError:
        pass
    token = os.environ.get("FINMIND_TOKEN", "")
    if not token:
        raise SystemExit("缺少 FINMIND_TOKEN")
    return token


def fetch(dataset: str, data_id: str, start: str, end: str, token: str) -> List[Dict[str, Any]]:
    params = {"dataset": dataset, "data_id": data_id, "start_date": start, "end_date": end}
    url = f"{BASE}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(request, timeout=120) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if int(payload.get("status") or 0) != 200:
        raise SystemExit(f"{dataset} status={payload.get('status')} msg={payload.get('msg')}")
    return payload.get("data") or []


def third_wednesday(year: int, month: int) -> date:
    weeks = calendar.monthcalendar(year, month)
    wednesdays = [w[calendar.WEDNESDAY] for w in weeks if w[calendar.WEDNESDAY] != 0]
    return date(year, month, wednesdays[2])


def monthly_contract(contract: str) -> tuple[date, str] | None:
    if len(contract) != 6 or not contract.isdigit():
        return None
    year, month = int(contract[:4]), int(contract[4:])
    if not 1 <= month <= 12:
        return None
    return third_wednesday(year, month), f"{year:04d}-{month:02d}"


def build_mtx(rows: List[Dict[str, Any]]) -> tuple[pd.DataFrame, pd.DataFrame]:
    parsed = []
    for row in rows:
        if row.get("trading_session") != "position":
            continue
        contract = str(row.get("contract_date") or "")
        expiry = monthly_contract(contract)
        if expiry is None:
            continue
        parsed.append({**row, "expiry": expiry[0], "contract": expiry[1]})
    if not parsed:
        raise SystemExit("no MTX monthly day-session rows")

    by_date: Dict[str, list] = {}
    for row in parsed:
        by_date.setdefault(str(row["date"]), []).append(row)

    selected = []
    for day in sorted(by_date):
        d = date.fromisoformat(day)
        candidates = [r for r in by_date[day] if r["expiry"] >= d]
        if not candidates:
            continue
        row = min(candidates, key=lambda r: (r["expiry"], -float(r.get("volume") or 0)))
        selected.append(row)

    frame = pd.DataFrame(selected).sort_values("date")
    front = frame[["date", "contract", "open", "max", "min", "close", "volume", "settlement_price", "open_interest"]].copy()
    front.columns = ["date", "contract", "open", "high", "low", "close", "volume", "settlement", "open_interest"]
    front = front.reset_index(drop=True)

    # continuous: adjust each roll by previous close / new close to remove gap
    adj = 1.0
    adjusted = []
    prev_contract = None
    for _, row in front.iterrows():
        if prev_contract is not None and row["contract"] != prev_contract:
            prev_close = adjusted[-1]["_adj_close"]
            adj *= prev_close / float(row["close"])
        adjusted.append({"date": row["date"], "open": row["open"], "high": row["high"], "low": row["low"], "close": row["close"], "volume": row["volume"], "contract": row["contract"], "_adj_close": float(row["close"]) * adj})
        prev_contract = row["contract"]
    cont = pd.DataFrame(adjusted)
    cont["adj_factor"] = cont["_adj_close"] / cont["close"]
    for col in ("open", "high", "low"):
        cont[col] = cont[col] * cont["adj_factor"]
    cont = cont[["date", "open", "high", "low", "close", "_adj_close", "volume", "contract"]].rename(columns={"_adj_close": "adj_close"})
    rolls = front[front["contract"] != front["contract"].shift(1)][["date", "contract"]].reset_index(drop=True)
    return front, cont, rolls


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2015-01-01")
    parser.add_argument("--end", default=date.today().isoformat())
    args = parser.parse_args()
    token = load_token()
    out = Path("data/finmind/market")
    out.mkdir(parents=True, exist_ok=True)
    taiex = fetch("TaiwanStockTotalReturnIndex", "TAIEX", args.start, args.end, token)
    tdf = pd.DataFrame(taiex).rename(columns={"price": "close"})
    tdf["date"] = pd.to_datetime(tdf["date"])
    tdf = tdf.sort_values("date")[["date", "close"]]
    tdf.to_csv(out / "TAIEX.csv", index=False, encoding="utf-8")
    print("TAIEX", len(tdf), tdf.date.min().date(), tdf.date.max().date())

    mtx = fetch("TaiwanFuturesDaily", "MTX", args.start, args.end, token)
    front, cont, rolls = build_mtx(mtx)
    front.to_csv(out / "MTX_front.csv", index=False, encoding="utf-8")
    cont.to_csv(out / "MTX.csv", index=False, encoding="utf-8")
    rolls.to_csv(out / "MTX_rolls.csv", index=False, encoding="utf-8")
    print("MTX front", len(front), front.date.min(), front.date.max())
    print("rolls", len(rolls))
    print(rolls.head(5).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
