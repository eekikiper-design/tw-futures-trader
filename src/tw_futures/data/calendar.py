"""台灣市場交易日曆（FinMind TaiwanStockTradingDate，TWSE/TAIFEX 休市一致）。

快取：data/market_trading_dates.csv（單欄 date，每列一個交易日）。
"""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

import pandas as pd

BASE = "https://api.finmindtrade.com/api/v4/data"
DEFAULT_PATH = Path("data/market_trading_dates.csv")


def fetch_trading_dates(start: str, end: str, token: str = "") -> pd.DatetimeIndex:
    """抓 FinMind 交易日曆，回傳 DatetimeIndex（normalized）。"""
    tok = token or os.environ.get("FINMIND_TOKEN", "")
    if not tok:
        raise RuntimeError("缺少 FINMIND_TOKEN")
    params = {"dataset": "TaiwanStockTradingDate", "start_date": start, "end_date": end}
    url = f"{BASE}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {tok}", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    rows = payload.get("data") or []
    if not rows:
        raise RuntimeError("FinMind TaiwanStockTradingDate 空資料")
    return pd.to_datetime([r["date"] for r in rows]).normalize()


def save_cache(dates: pd.DatetimeIndex, path=None) -> Path:
    p = Path(path) if path else DEFAULT_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    pd.Series(dates.date, name="date").to_csv(p, index=False)
    return p


def load_trading_dates(path=None) -> set[date]:
    """從快取載入交易日，回傳 set[date]；無快取回傳空 set。"""
    p = Path(path) if path else DEFAULT_PATH
    if not p.exists():
        return set()
    df = pd.read_csv(p, parse_dates=["date"])
    return set(df["date"].dt.date)
