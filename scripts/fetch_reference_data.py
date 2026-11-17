#!/usr/bin/env python3
"""抓取 TAIFEX 參考資料：最後結算價、部位限制、費率表。"""

from __future__ import annotations

import argparse
import json
import urllib.request
from datetime import datetime
from io import StringIO
from pathlib import Path

import pandas as pd

BASE = "https://openapi.taifex.com.tw/v1"


def _get(url: str) -> str:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8")


def final_settlement(text: str) -> pd.DataFrame:
    df = pd.read_csv(StringIO(text), encoding="utf-8")
    rename = {"到期日": "date", "商品代號": "contract", "商品名稱": "contract_name", "契約月份": "delivery_month", "最後結算價": "settlement_price"}
    df = df.rename(columns=rename)
    df["settlement_price"] = pd.to_numeric(df["settlement_price"], errors="coerce")
    return df[list(rename.values())]


def position_limit(rows: list[dict]) -> pd.DataFrame:
    frame = pd.DataFrame(rows).rename(columns={"Institution/Proprietary": "institution_proprietary"})
    for col in ("Individual", "institution_proprietary", "MarketMaker"):
        if col in frame:
            frame[col] = pd.to_numeric(frame[col], errors="coerce")
    return frame


def fee_schedule(rows: list[dict]) -> pd.DataFrame:
    frame = pd.DataFrame(rows).rename(columns={
        "TransactionFee": "transaction_fee", "ClearingFee": "clearing_fee",
        "SettlementFee": "settlement_fee", "FuturesTransactionTaxRate": "transaction_tax_rate",
    })
    for col in ("transaction_fee", "clearing_fee", "settlement_fee"):
        if col in frame:
            frame[col] = pd.to_numeric(frame[col], errors="coerce")
    frame["transaction_tax_rate"] = frame["transaction_tax_rate"].astype(str).str.strip().str.replace("%", "").replace("", "0")
    frame["transaction_tax_rate"] = pd.to_numeric(frame["transaction_tax_rate"], errors="coerce")
    return frame


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="data/reference")
    args = parser.parse_args()
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    fs_text = _get(f"{BASE}/FinalSettlementPriceSSF")
    final_settlement(fs_text).to_csv(out / "final_settlement_price_ssf.csv", index=False, encoding="utf-8")
    pl = json.loads(_get(f"{BASE}/PositionLimitEquity"))
    position_limit(pl).to_csv(out / "position_limit_equity.csv", index=False, encoding="utf-8")
    fee = json.loads(_get(f"{BASE}/FuturesAndOptionsFeeSchedule"))
    fee_schedule(fee).to_csv(out / "fee_schedule.csv", index=False, encoding="utf-8")
    meta = {"fetched_at": datetime.now().astimezone().isoformat(timespec="seconds"), "counts": {"final_settlement": len(fs_text.splitlines()) - 1, "position_limit": len(pl), "fee_schedule": len(fee)}}
    (out / "latest.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", meta["counts"], "to", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
