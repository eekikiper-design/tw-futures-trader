#!/usr/bin/env python3
"""每日摘要：讀監控/回測狀態，產生「易懂」摘要並送 Telegram（供主管 08:00 掃一眼）。

讀取：
  - reports/sgx/spread_signal.json（最新訊號：Z、倉位、價差、雙腿價格）
  - 歷史 baseline（價差均值/標準差，w=0.25、六年樣本）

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

W_COEF = 0.25
WINDOW = 10


def load_baseline():
    """六年 baseline（w=0.25，排除凌晨盤 + 換月日）。"""
    try:
        txf = pd.concat([
            pd.read_csv("data/intraday/TXF_1min_ext.csv", parse_dates=["time"]).set_index("time")["close"],
            pd.read_csv("data/intraday/TXF_1min.csv", parse_dates=["time"]).set_index("time")["close"],
        ])
        txf = txf[~txf.index.duplicated(keep="last")].sort_index()
        twn = pd.concat([
            pd.read_csv("data/sgx/twn/twn_1min_ext.csv", parse_dates=["ts"]).set_index("ts")["close"],
            pd.read_csv("data/sgx/twn/twn_1min.csv", parse_dates=["ts"]).set_index("ts")["close"],
        ])
        twn = twn[~twn.index.duplicated(keep="last")].sort_index()
        m = ~((twn.index.hour < 5) | ((twn.index.hour == 5) & (twn.index.minute < 15)))
        twn = twn[m]
        try:
            fx = pd.read_csv("data/sgx/usdtwd_full.csv", index_col=0, parse_dates=True).squeeze()
            fx = fx.iloc[:, 0] if fx.ndim == 2 else fx
            fx.index = fx.index.tz_localize(None).normalize()
        except Exception:
            import yfinance as yf
            fx = yf.Ticker("TWD=X").history(period="max")["Close"]
            fx.index = fx.index.tz_localize(None).normalize()
        txf_d = txf.resample("D").last().dropna()
        twn_d = twn.resample("D").last().dropna()
        both = pd.concat([txf_d, twn_d], axis=1, join="inner").dropna()
        both.columns = ["txf", "twn"]
        fm = pd.read_csv("data/sgx/twn/twn_frontmonth.csv", parse_dates=["date"]).set_index("date")["front_month"]
        roll_days = set(pd.Timestamp(d).normalize() for d in fm.index[fm != fm.shift(1)])
        both = both.drop(both.index[both.index.normalize().isin(roll_days)])
        fx_map = fx.reindex(both.index.normalize().unique(), method="ffill")
        fx_hist = both.index.normalize().map(fx_map).values
        spread = np.log(both.txf.values) - np.log(both.twn.values) - W_COEF * np.log(fx_hist)
        s = pd.Series(spread)
        return str(both.index[-1].date()), float(s.rolling(WINDOW).mean().iloc[-1]), float(s.rolling(WINDOW).std().iloc[-1])
    except Exception:
        return None, None, None


def z_desc(z, pos="flat") -> str:
    """白話解讀 Z-score（依是否持倉調整措辭）。"""
    if z is None:
        return "無訊號"
    az = abs(z)
    if az >= 2:
        if pos in ("long", "short"):
            return "價差偏高" if z > 0 else "價差偏低"
        return "進場訊號已觸發：做空" if z > 0 else "進場訊號已觸發：做多"
    if az >= 1:
        return "價差偏離，接近進場"
    if az >= 0.5:
        return "價差略偏，留意"
    return "價差正常，觀望中"


def position_desc(pos) -> str:
    """倉位白話。"""
    if pos == "short":
        return "🔴 做空價差（賣台指期、買富台指）"
    if pos == "long":
        return "🟢 做多價差（買台指期、賣富台指）"
    return "⚪ 空手（觀望中）"


def fmt(x, nd=0) -> str:
    """千分位格式化。"""
    try:
        return f"{float(x):,.{nd}f}"
    except (TypeError, ValueError):
        return str(x)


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
    sig = {}
    p = Path("reports/sgx/spread_signal.json")
    if p.exists():
        try:
            sig = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    asof, mean, std = load_baseline()

    t = now.time()
    is_night = t >= time(15, 0) or t <= time(5, 0)
    sess = "夜盤" if is_night else "日盤/休市"

    z = sig.get("z")
    pos = sig.get("position", "flat")

    lines = [f"📊 台指 vs 富台指 價差監測｜{now:%m/%d %H:%M} {sess}"]
    lines.append("")
    lines.append(position_desc(pos))
    if z is not None:
        lines.append(f"   （{z_desc(z, pos)}，Z={z:+.1f}）")
    lines.append("")
    if sig.get("txf_mid") is not None and sig.get("twn_price") is not None:
        lines.append(f"📐 台指期 {fmt(sig.get('txf_mid'))}｜富台指 {fmt(sig.get('twn_price'), 1)}")
    if sig.get("spread") is not None and mean is not None and std is not None:
        lines.append(f"   價差 {float(sig.get('spread')):.3f}｜均值 {mean:.3f}｜波動 {std*100:.2f}%")
    lines.append("")
    if pos == "short":
        lines.append("🎯 平倉：價差回到 Z = 進場Z − 1.5")
        lines.append("   ⛔ 停損：價差跌逾 3%")
    elif pos == "long":
        lines.append("🎯 平倉：價差回到 Z = 進場Z + 1.5")
        lines.append("   ⛔ 停損：價差跌逾 3%")
    else:
        lines.append("🎯 進場：Z 破 +2.0 做空／破 -2.0 做多")
    lines.append("")
    lines.append("📌 進度：✅回測 → ✅監測 → 🔶Paper → ⬜實盤 → ⬜自動化")

    text = "\n".join(lines)
    ok = send_telegram(text)
    print("已送 Telegram" if ok else "發送失敗")
    print(text)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
