"""USD/TWD 匯率抓取（FinMind TaiwanExchangeRate，來源台銀）。

輸出 Series：index=date（交易日），value=USD/TWD 即期中價（spot_buy/spot_sell 平均）。
"""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

BASE = "https://api.finmindtrade.com/api/v4/data"
FX_CACHE = Path("data/sgx/usdtwd_daily.csv")


def fetch_usd_twd(days: int = 40, token: str = "") -> pd.Series:
    """抓 FinMind USD 即期中價，回傳 Series(index=date, value=mid)。

    spot_buy/spot_sell 為台銀即期買入/賣出，負值（-99）表示當日無即期報價（過濾）。
    token 未提供時，從環境變數 FINMIND_TOKEN 讀取。
    """
    tok = token or os.environ.get("FINMIND_TOKEN", "")
    if not tok:
        raise RuntimeError("缺少 FINMIND_TOKEN")
    params = {
        "dataset": "TaiwanExchangeRate",
        "data_id": "USD",
        "start_date": (date.today() - timedelta(days=days)).isoformat(),
        "end_date": date.today().isoformat(),
    }
    url = f"{BASE}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {tok}", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    rows = payload.get("data") or []
    if not rows:
        raise RuntimeError("FinMind TaiwanExchangeRate 空資料")
    df = pd.DataFrame(rows)
    for col in ("spot_buy", "spot_sell"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df[(df["spot_buy"] > 0) & (df["spot_sell"] > 0)].copy()
    if df.empty:
        raise RuntimeError("FinMind 無有效即期匯率")
    df["mid"] = (df["spot_buy"] + df["spot_sell"]) / 2
    df["date"] = pd.to_datetime(df["date"])
    return df.set_index("date")["mid"].sort_index()


def load_fx_daily(days: int = 40, cache: Path = FX_CACHE) -> pd.Series:
    """USD/TWD 日資料（FinMind 台銀即期中價），有近期快取就用；失敗回退舊快取。

    抓取失敗時回退到舊快取（即使過期），避免監控因網路瞬斷崩潰。
    """
    now = pd.Timestamp.now()
    cached = None
    if cache.exists():
        try:
            cached = pd.read_csv(cache, index_col=0, parse_dates=True).squeeze()
            if len(cached) and (now.normalize() - cached.index[-1].normalize()).days <= 1:
                return cached
        except Exception:
            cached = None
    try:
        fx = fetch_usd_twd(days)
        if len(fx):
            cache.parent.mkdir(parents=True, exist_ok=True)
            fx.to_csv(cache)
            return fx
    except Exception:
        pass
    if cached is not None and len(cached):
        return cached
    raise RuntimeError("USD/TWD 匯率無快取且 FinMind 抓取失敗")
