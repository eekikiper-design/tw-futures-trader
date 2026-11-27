"""SGX 富台指（TWN / FTSE Taiwan Index Futures）分鐘資料 loader。

資料來源：SGX 官方歷史資料（免費，tick 級）
下載腳本：scripts/fetch_twn_minute.py

用法：
    from tw_futures.data.sgx_twn import load_twn_1min, TWN_MANIFEST
    df = load_twn_1min()  # DataFrame，index=ts，欄位 open/high/low/close/volume
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

# 資料清單（manifest）：完整溯源，供可重複利用
TWN_MANIFEST = {
    "dataset": "sgx_twn_1min",
    "source": "SGX 官方歷史資料",
    "source_url": "https://links.sgx.com/1.0.0/derivatives-historical/{index}/WEBPXTICK_DT.zip",
    "contract": "TWN (FTSE Taiwan Index Futures，富台指)",
    "exchange": "SGX 新加坡交易所",
    "currency": "USD",
    "multiplier": "指數 × 40 美元",
    "schema": ["ts", "open", "high", "low", "close", "volume"],
    "frequency": "1 分鐘",
    "filter": "Message Code == 'T'（成交）；近月契約（當日成交筆數最多的交割月份，自然換月）",
    "aggregation": "tick → 1 分鐘 OHLC",
    "date_range": "2024-01-02 ~ 2026-11-26（756 交易日）",
    "regenerate": "python scripts/fetch_twn_minute.py --start 2024-01-01 --end 2026-11-26",
    "notes": (
        "台指期 TXF 是台幣計價，TWN 是美元計價；"
        "對齊時需用 USD/TWD 匯率換算成同幣別。"
        "欄位定義見 SGX TickData_structure.dat（Price=f[7]、MessageCode=f[8]、Volume=f[9]）。"
    ),
}

DEFAULT_PATH = Path("data/sgx/twn/twn_1min.csv")


def load_twn_1min(path=None) -> pd.DataFrame:
    """載入富台指 1 分鐘 OHLC，回傳 DataFrame（index=ts，已 parse 成 datetime）。"""
    p = Path(path) if path else DEFAULT_PATH
    df = pd.read_csv(p, parse_dates=["ts"])
    return df.set_index("ts")


def load_twn_daily(path=None) -> pd.DataFrame:
    """載入富台指「日線」收盤（分鐘 resample 到日，取當日最後一筆）。"""
    df = load_twn_1min(path)
    return df["close"].resample("D").last().dropna()
