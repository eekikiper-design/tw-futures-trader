#!/usr/bin/env python3
"""近似 as-of universe：股票期貨候選池 + 歷史成交金額。"""

from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

BASE = "https://api.finmindtrade.com/api/v4/data"
USAGE = "https://api.web.finmindtrade.com/v2/user_info"

SECTOR_MAP = {
    "半導體業": "semiconductor",
    "電子工業": "electronics",
    "電子零組件業": "electronics",
    "電腦及週邊設備業": "electronics",
    "光電業": "electronics",
    "其他電子類": "electronics",
    "其他電子業": "electronics",
    "電子通路業": "electronics",
    "金融保險": "finance",
    "航運業": "shipping",
    "通信網路業": "telecom",
    "塑膠工業": "plastics",
    "鋼鐵工業": "steel_cement",
    "水泥工業": "steel_cement",
    "汽車工業": "auto",
}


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


def norm(value: str) -> str:
    return re.sub(r"\s+", "", value.replace("臺", "台").replace("（", "(").replace("）", ")").replace("*", ""))


def fetch(dataset: str, token: str, data_id: str | None = None, start: str | None = None, end: str | None = None) -> list:
    params = {"dataset": dataset}
    if data_id:
        params["data_id"] = data_id
    if start:
        params["start_date"] = start
    if end:
        params["end_date"] = end
    url = f"{BASE}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(request, timeout=120) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if int(payload.get("status") or 0) != 200:
        raise SystemExit(f"{dataset} status={payload.get('status')} msg={payload.get('msg')}")
    return payload.get("data") or []


def main() -> int:
    token = load_token()
    info = fetch("TaiwanStockInfo", token)
    fut = fetch("TaiwanFutOptDailyInfo", token)
    name_to_id = {}
    industry = {}
    for row in info:
        name_to_id.setdefault(norm(row["stock_name"]), row["stock_id"])
        industry[row["stock_id"]] = row.get("industry_category", "")
    candidates = {}
    for row in fut:
        nm = norm(row["name"])
        if row["type"] == "TaiwanFuturesDaily":
            if nm.endswith("(股票期貨)"):
                base = nm[: -len("(股票期貨)")]
            elif nm.endswith("期貨") and not nm.startswith("小型"):
                base = nm[:-2]
            else:
                continue
        elif row["type"] == "TaiwanOptionDaily" and "(股票期貨/選擇權)" in row["name"]:
            base = nm.replace("(股票期貨/選擇權)", "")
        else:
            continue
        sid = name_to_id.get(base)
        if sid:
            candidates.setdefault(sid, row["code"])
    rows = []
    for sid, code in sorted(candidates.items()):
        sector = SECTOR_MAP.get(industry.get(sid, ""))
        if not sector:
            continue
        rows.append({"symbol": sid, "name": name_to_id_name(sid, info), "sector": sector, "futures_code": code, "industry": industry.get(sid, "")})
    universe = pd.DataFrame(rows)
    out = Path("data/asof")
    out.mkdir(parents=True, exist_ok=True)
    universe.to_csv(out / "universe.csv", index=False, encoding="utf-8")
    print("universe", len(universe))
    usage = json.loads(urllib.request.urlopen(urllib.request.Request(USAGE, headers={"Authorization": f"Bearer {token}"}), timeout=30).read())
    print("quota", usage.get("user_count"), "/", usage.get("api_request_limit"))
    price_dir = out / "prices"; price_dir.mkdir(parents=True, exist_ok=True)
    for idx, row in universe.iterrows():
        path = price_dir / f"{row.symbol}.csv"
        if path.exists():
            continue
        data = fetch("TaiwanStockPrice", token, data_id=row.symbol, start="2015-01-05", end="2022-12-30")
        pd.DataFrame(data).to_csv(path, index=False, encoding="utf-8")
        print(f"{row.symbol} {row.name} {len(data)}")
    print("done")
    return 0


def name_to_id_name(sid: str, info: list) -> str:
    for row in info:
        if row["stock_id"] == sid:
            return row["stock_name"]
    return sid


if __name__ == "__main__":
    raise SystemExit(main())
