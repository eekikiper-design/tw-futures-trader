#!/usr/bin/env python3
"""台指期(TXF) vs 富台指(TWN) 價差即時監控（PAPER，不下單）。

資料源：
  - 台指期 TXF 夜盤：Shioaji（即時 bid/ask，近月契約）
  - 富台指 TWN：yfinance 1 分鐘（輪詢，可能延遲；近月 TWN-Z26.SI 等）
  - 富台指 proxy FLTW：yfinance（美股即時，交叉驗證）
  - 匯率 USD/TWD：yfinance

訊號（優化後指標）：Z-score = (價差 − 10日均) / 10日σ
  進場 |Z|>2、出場 |Z|<0.5（滯後）

輸出：
  data/sgx/spread_monitor.csv（每分鐘 append）
  reports/sgx/spread_signal.json（最新狀態）

用法：
  python scripts/monitor_spread.py --once          # 抓一次
  python scripts/monitor_spread.py --minutes 390   # 監控 390 分鐘
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf
from dotenv import load_dotenv

sys.path.insert(0, str(Path("src").resolve()))
from tw_futures.data.sgx_twn import load_twn_daily  # noqa: E402

OUT_CSV = Path("data/sgx/spread_monitor.csv")
OUT_JSON = Path("reports/sgx/spread_signal.json")

ENTRY_Z = 2.0
EXIT_HYST = 0.5
WINDOW = 10


def load_baseline() -> dict:
    txf = pd.read_csv("data/intraday/TXF_1min.csv", parse_dates=["time"]).set_index("time")["close"]
    twn_d = load_twn_daily()
    fx = yf.Ticker("TWD=X").history(period="max")["Close"]
    fx.index = fx.index.tz_localize(None).normalize()
    txf_d = txf.resample("D").last().dropna()
    both = pd.concat([txf_d, twn_d], axis=1, join="inner").dropna()
    both.columns = ["txf", "twn"]
    fx_map = fx.reindex(both.index.normalize().unique(), method="ffill")
    twn_twd = both.twn * both.index.normalize().map(fx_map).values
    spread = np.log(both.txf) - np.log(twn_twd)
    return {
        "asof": str(both.index[-1].date()),
        "mean": float(spread.rolling(WINDOW).mean().iloc[-1]),
        "std": float(spread.rolling(WINDOW).std().iloc[-1]),
    }


def fetch_twn_price() -> dict:
    for sym in ["TWN-Z26.SI", "TWN-X26.SI", "TWN-H27.SI", "TWN-F27.SI"]:
        try:
            h = yf.Ticker(sym).history(period="1d", interval="1m")
            if len(h):
                return {"twn_sym": sym, "twn_price": float(h.Close.iloc[-1])}
        except Exception:
            continue
    return {}


def fetch_fltw_price() -> float | None:
    try:
        h = yf.Ticker("FLTW").history(period="1d", interval="1m")
        if len(h):
            return float(h.Close.iloc[-1])
    except Exception:
        pass
    return None


def send_telegram(text: str) -> bool:
    """用 TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID 直接發訊息（不依賴 bot 長輪詢）。"""
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        return False
    try:
        import urllib.parse
        import urllib.request
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        data = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode()
        with urllib.request.urlopen(url, data=data, timeout=10):
            return True
    except Exception:
        return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--minutes", type=int, default=0)
    args = ap.parse_args()

    baseline = load_baseline()
    print(f"baseline: asof={baseline['asof']} mean={baseline['mean']:.4f} std={baseline['std']:.4f}")

    load_dotenv(".env")
    import shioaji as sj
    api = sj.Shioaji()
    api.login(api_key=os.environ["SJ_API_KEY"].strip(), secret_key=os.environ["SJ_SEC_KEY"].strip())
    txf = api.contracts.futures("TXF")[0]  # 近月
    print(f"TXF 近月 = {txf.code}")

    txf_latest = {}
    @api.on_bidask_fop_v1()
    def on_fop(bidask):
        if bidask.code == txf.code and len(bidask.bid_price) and bidask.bid_price[0]:
            txf_latest["bid"] = float(bidask.bid_price[0])
            txf_latest["ask"] = float(bidask.ask_price[0])
            txf_latest["ts"] = datetime.now().isoformat(timespec="seconds")
    api.subscribe(txf, quote_type=sj.QuoteType.BidAsk)
    time.sleep(3)  # 等第一筆 bid/ask

    state = {"prev_signal": "觀望"}

    def step():
        twn = fetch_twn_price()
        fltw = fetch_fltw_price()
        fx_now = yf.Ticker("TWD=X").fast_info.last_price
        bid = txf_latest.get("bid")
        ask = txf_latest.get("ask")
        if not twn or not bid or not fx_now:
            print("資料不齊（TWN/TXF/FX），跳過")
            return
        txf_mid = (bid + ask) / 2
        twn_twd = twn["twn_price"] * float(fx_now)
        spread = np.log(txf_mid) - np.log(twn_twd)
        z = (spread - baseline["mean"]) / baseline["std"]
        res = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "txf_code": txf.code, "txf_bid": bid, "txf_ask": ask, "txf_mid": round(txf_mid, 1),
            "twn_sym": twn.get("twn_sym"), "twn_price": twn.get("twn_price"),
            "fltw_price": fltw, "usdtwd": round(float(fx_now), 4),
            "twn_twd": round(twn_twd, 1), "spread": round(float(spread), 5), "z": round(float(z), 3),
        }
        OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
        first = not OUT_CSV.exists()
        with open(OUT_CSV, "a", encoding="utf-8") as f:
            if first:
                f.write(",".join(res.keys()) + "\n")
            f.write(",".join("" if v is None else str(v) for v in res.values()) + "\n")
        OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
        OUT_JSON.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        signal = "多價差" if z < -ENTRY_Z else ("空價差" if z > ENTRY_Z else "觀望")
        print(f"[{res['ts']}] TXF={txf_mid:.0f} TWN={twn['twn_price']:.1f} "
              f"價差={float(spread):.4f} Z={z:+.2f} → {signal}")
        # 訊號變化（Z 突破 ±2）→ Telegram 推播
        if signal != state["prev_signal"]:
            if signal != "觀望":
                send_telegram(f"⚠️ 台指/富台指 價差訊號：Z={z:+.2f} → {signal}\n"
                              f"TXF={txf_mid:.0f} TWN={twn['twn_price']:.1f} 價差={float(spread):.4f}")
            elif state["prev_signal"] != "觀望":
                send_telegram(f"✅ 價差回歸平倉訊號：Z={z:+.2f} → 觀望\n"
                              f"TXF={txf_mid:.0f} TWN={twn['twn_price']:.1f}")
            state["prev_signal"] = signal

    if args.once:
        step()
    elif args.minutes > 0:
        for _ in range(args.minutes):
            step()
            time.sleep(60)
    api.logout()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
