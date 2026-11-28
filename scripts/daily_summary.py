#!/usr/bin/env python3
"""每日摘要：讀監控/回測狀態，產生摘要並送 Telegram（供主管 08:00 掃一眼）。

讀取：
  - data/sgx/spread_monitor.csv（即時監測流水，若有）
  - reports/sgx/spread_signal.json（最新訊號）
  - 歷史 baseline（價差均值/標準差）

輸出：Telegram 訊息（TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID）
"""

from __future__ import annotations

import json
import os
from datetime import datetime, time
from pathlib import Path

import numpy as np
import pandas as pd
from dotenv import load_dotenv


def load_baseline():
    try:
        sys.path.insert(0, str(Path("src").resolve()))
        from tw_futures.data.sgx_twn import load_twn_daily
        txf = pd.read_csv("data/intraday/TXF_1min.csv", parse_dates=["time"]).set_index("time")["close"]
        twn_d = load_twn_daily()
        import yfinance as yf
        fx = yf.Ticker("TWD=X").history(period="max")["Close"]
        fx.index = fx.index.tz_localize(None).normalize()
        txf_d = txf.resample("D").last().dropna()
        both = pd.concat([txf_d, twn_d], axis=1, join="inner").dropna()
        both.columns = ["txf", "twn"]
        fx_map = fx.reindex(both.index.normalize().unique(), method="ffill")
        twn_twd = both.twn * both.index.normalize().map(fx_map).values
        spread = np.log(both.txf) - np.log(twn_twd)
        return both.index[-1].date(), float(spread.rolling(10).mean().iloc[-1]), float(spread.rolling(10).std().iloc[-1])
    except Exception:
        return None, None, None


def send_telegram(text: str) -> bool:
    load_dotenv(".env")
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        print("未設定 TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID")
        return False
    import urllib.parse
    import urllib.request
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode()
    with urllib.request.urlopen(url, data=data, timeout=10):
        return True


def main() -> int:
    now = datetime.now()
    # 讀最新訊號
    sig = {}
    p = Path("reports/sgx/spread_signal.json")
    if p.exists():
        try:
            sig = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    # 讀監測流水（最新一筆）
    mon = {}
    m = Path("data/sgx/spread_monitor.csv")
    if m.exists():
        try:
            df = pd.read_csv(m)
            if len(df):
                mon = df.iloc[-1].to_dict()
        except Exception:
            pass
    asof, mean, std = load_baseline()

    lines = [f"📊 每日摘要 {now.strftime('%Y-%m-%d %H:%M')}"]
    lines.append("")
    # 開盤判斷
    t = now.time()
    is_night = t >= time(15, 0) or t <= time(5, 0)
    lines.append(f"盤勢：{'夜盤時段' if is_night else '日盤/休市'}")
    if sig:
        lines.append(f"最新訊號：Z={sig.get('z')} ({sig.get('ts', '')[:16]})")
        lines.append(f"  TXF={sig.get('txf_mid')} TWN={sig.get('twn_price')} 價差={sig.get('spread')}")
    else:
        lines.append("最新訊號：尚無（監測未跑或休市）")
    if mean is not None:
        lines.append(f"Baseline：均值 {mean:.4f} σ {std:.4f}（asof {asof}）")
    lines.append("")
    lines.append("里程碑：✅回測 → 🔶監測 → ⬜Paper → ⬜實盤 → ⬜自動化")
    text = "\n".join(lines)
    ok = send_telegram(text)
    print("已送 Telegram" if ok else "發送失敗")
    print(text)
    return 0 if ok else 1


if __name__ == "__main__":
    import sys
    raise SystemExit(main())
