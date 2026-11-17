#!/usr/bin/env python3
"""抓取 TAIFEX 股票期貨契約調整資料（snapshot）。"""

from __future__ import annotations

import argparse
import json
import urllib.request
from datetime import datetime
from pathlib import Path

import pandas as pd

BASE = "https://openapi.taifex.com.tw/v1"
ENDPOINTS = {
    "contract_adj": "ContractAdj",
    "ssf_adjusted_info": "SSFAdjustedInfo",
    "ssf_referred_opening_price": "SSFRefferedOpeningPrice",
}


def fetch(name: str) -> list[dict]:
    req = urllib.request.Request(f"{BASE}/{ENDPOINTS[name]}", headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def normalize_contract_adj(rows: list[dict]) -> pd.DataFrame:
    out = []
    for r in rows:
        out.append({
            "contract": r.get("Contact", ""),
            "stock_name": r.get("StockName", ""),
            "stock_id": r.get("StockId", ""),
            "cash_dividend": float(r.get("CashDividend(CapitalRepayment)NTD/share", "0") or 0),
            "stock_dividend": float(r.get("StockDividend", "0") or 0),
            "corporate_action": r.get("CorporateAction", ""),
            "adjustment_date": r.get("AdjustmentDate", ""),
        })
    return pd.DataFrame(out)


def normalize_referred(rows: list[dict]) -> pd.DataFrame:
    out = []
    for r in rows:
        out.append({
            "date": r.get("Date", ""),
            "stock_code": r.get("StockCode", ""),
            "contract_name": r.get("ContractName", ""),
            "ticker_symbol": r.get("TickerSymbol", ""),
            "delivery_month": r.get("DeliveryMonth", ""),
            "referred_opening_price": r.get("ReferredOpeningPrice", ""),
        })
    return pd.DataFrame(out)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="data/contract_adj")
    args = parser.parse_args()
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    adj = fetch("contract_adj"); info = fetch("ssf_adjusted_info"); ref = fetch("ssf_referred_opening_price")
    normalize_contract_adj(adj).to_csv(out / "contract_adj.csv", index=False, encoding="utf-8")
    pd.DataFrame(info).to_csv(out / "ssf_adjusted_info.csv", index=False, encoding="utf-8")
    normalize_referred(ref).to_csv(out / "ssf_referred_opening_price.csv", index=False, encoding="utf-8")
    meta = {"fetched_at": datetime.now().astimezone().isoformat(timespec="seconds"), "counts": {"contract_adj": len(adj), "ssf_adjusted_info": len(info), "referred_opening_price": len(ref)}}
    (out / "latest.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", meta["counts"], "to", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
