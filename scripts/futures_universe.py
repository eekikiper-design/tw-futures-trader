#!/usr/bin/env python3
"""建立股票期貨 availability（以目前 33 檔龍頭對應 TAIFEX 代碼）。"""

from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path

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


def norm(value: str) -> str:
    return re.sub(r"\s+", "", value.replace("臺", "台").replace("（", "(").replace("）", ")").replace("*", ""))


def main() -> int:
    token = load_token()
    info = fetch("TaiwanStockInfo", token)
    fut_info = fetch("TaiwanFutOptDailyInfo", token)
    stock_names = {row["stock_id"]: row["stock_name"] for row in info}
    futures_rows = [row for row in fut_info if row.get("type") == "TaiwanFuturesDaily"]
    option_rows = [row for row in fut_info if row.get("type") == "TaiwanOptionDaily"]

    # current leaders from sectors.yaml
    import yaml
    sectors = yaml.safe_load(Path("config/sectors.yaml").read_text(encoding="utf-8"))
    symbols = sorted({symbol for sector in sectors["sectors"].values() for symbol in sector["leaders"]})

    rows = []
    for symbol in symbols:
        name = stock_names.get(symbol, "")
        candidates = []
        if name:
            exact = [r for r in futures_rows if norm(r["name"]) == norm(name + "期貨")]
            candidates.extend((r["code"], r["name"]) for r in exact)
            option = [r for r in option_rows if norm(r["name"]) == norm(name + "(股票期貨/選擇權)")]
            for row in option:
                code = str(row["code"])
                if not code.endswith("F"):
                    candidates.append((code + "F", name + "期貨"))
        # de-dup, prefer non-small codes
        seen = set(); chosen = []
        for code, cname in candidates:
            if code in seen:
                continue
            seen.add(code)
            if code.startswith("Q"):
                continue
            chosen.append((code, cname))
        chosen.sort(key=lambda item: (not item[0].endswith("F"), item[0][-1:].isdigit(), len(item[0])))
        if not chosen:
            rows.append({"symbol": symbol, "name": name, "futures_code": None, "first_date": None, "last_date": None, "days": 0})
            continue
        code, cname = chosen[0]
        try:
            data = fetch("TaiwanFuturesDaily", token, data_id=code, start="2015-01-05", end="2026-11-13")
        except SystemExit:
            data = []
        dates = sorted({row["date"] for row in data if row.get("trading_session") == "position" and re.fullmatch(r"\d{6}", str(row.get("contract_date") or ""))})
        rows.append({
            "symbol": symbol,
            "name": name,
            "futures_code": code,
            "first_date": dates[0] if dates else None,
            "last_date": dates[-1] if dates else None,
            "days": len(dates),
        })
        print(f"{symbol} {name}: {code} {dates[0] if dates else 'NO DATA'}")
    out = Path("data/universe")
    out.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(rows)
    frame.to_csv(out / "futures_availability.csv", index=False, encoding="utf-8")
    print("mapped", int(frame.futures_code.notna().sum()), "/", len(frame))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
