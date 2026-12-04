#!/usr/bin/env python3
"""台指期(TXF) vs 富台指(TWN) 價差即時監控 + 訊號 + 倉位管理 + 通知（PAPER，不下單）。

資料源：
  - 台指期 TXF 夜盤：Shioaji 即時 bid/ask（近月）
  - 富台指 TWN：yfinance 1 分鐘輪詢（近月 TWN-Z26.SI 等）
  - 匯率 USD/TWD：yfinance

訊號（優化後）：Z-score，進場 |Z|>2、出場 |Z|<0.5（滯後）、10 日窗

倉位管理（持久化，一筆一筆做，平倉後才能再進）：
  data/sgx/position.json = {"state":"flat|long|short","entry":{...},"ts":...}

輸出：
  data/sgx/spread_monitor.csv（每分鐘流水）
  reports/sgx/spread_signal.json（最新狀態 + 心跳，供 agent/watchdog 讀）
  進出場時：Telegram 通知「你」＋寫 signal.json 通知「我(agent)」

用法：
  python scripts/monitor_spread.py --once          # 抓一次
  python scripts/monitor_spread.py --minutes 840   # 夜盤監控（15:00~05:00）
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
POSITION = Path("data/sgx/position.json")

ENTRY_Z = 2.0
EXIT_HYST = 0.5
STOP_PCT = 0.03   # live 安全網：-3% 日內硬停損（寬到平常不觸發，只防結構性斷裂）
WINDOW = 10
W_COEF = 0.25     # 匯率加權係數（s(w) = ln(TXF) − ln(TWN) − w×ln(FX)）

FX_CACHE = Path("data/sgx/usdtwd_daily.csv")


def load_fx_daily() -> pd.Series:
    """載入 USD/TWD 日資料：有今日快取就用快取，否則重抓（固定範圍 + 超時）。

    網路不穩時 yfinance 的 period="max" 大下載易卡死，改用「快取 + 固定範圍」。
    重抓失敗（空資料／非 DatetimeIndex）時回退到舊快取，避免監控因網路瞬斷崩潰。
    """
    now = pd.Timestamp.now()
    cached = None
    if FX_CACHE.exists():
        try:
            cached = pd.read_csv(FX_CACHE, index_col=0, parse_dates=True).squeeze()
            if len(cached) and (now.normalize() - cached.index[-1].normalize()).days <= 1:
                return cached
        except Exception:
            cached = None
    # 重抓：固定範圍（涵蓋 TWN 資料起點 2024），加超時，避免 period="max" 大下載卡死
    try:
        fx = yf.Ticker("TWD=X").history(start="2023-06-01", timeout=15)["Close"]
        if len(fx) and isinstance(fx.index, pd.DatetimeIndex):
            fx.index = fx.index.tz_localize(None).normalize()
            FX_CACHE.parent.mkdir(parents=True, exist_ok=True)
            fx.to_csv(FX_CACHE)
            return fx
    except Exception:
        pass
    # 重抓失敗：回退到舊快取（即使過期），避免監控崩潰
    if cached is not None and len(cached):
        return cached
    raise RuntimeError("USD/TWD 匯率無快取且重抓失敗")


def load_position() -> dict:
    if POSITION.exists():
        try:
            return json.loads(POSITION.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"state": "flat", "entry": None, "ts": None}


def save_position(pos: dict):
    POSITION.parent.mkdir(parents=True, exist_ok=True)
    POSITION.write_text(json.dumps(pos, ensure_ascii=False, indent=2), encoding="utf-8")


def send_telegram(text: str) -> bool:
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


def load_baseline() -> dict:
    """六年 baseline（2021-2023 ext + 2024-2026 current），排除凌晨盤 + 換月日。"""
    # 台指期：六年
    txf = pd.concat([
        pd.read_csv("data/intraday/TXF_1min_ext.csv", parse_dates=["time"]).set_index("time")["close"],
        pd.read_csv("data/intraday/TXF_1min.csv", parse_dates=["time"]).set_index("time")["close"],
    ])
    txf = txf[~txf.index.duplicated(keep="last")].sort_index()
    # 富台指：六年，排除凌晨盤（00:00-05:15）
    twn = pd.concat([
        pd.read_csv("data/sgx/twn/twn_1min_ext.csv", parse_dates=["ts"]).set_index("ts")["close"],
        pd.read_csv("data/sgx/twn/twn_1min.csv", parse_dates=["ts"]).set_index("ts")["close"],
    ])
    twn = twn[~twn.index.duplicated(keep="last")].sort_index()
    m = ~((twn.index.hour < 5) | ((twn.index.hour == 5) & (twn.index.minute < 15)))
    twn = twn[m]

    fx = load_fx_daily()
    txf_d = txf.resample("D").last().dropna()
    twn_d = twn.resample("D").last().dropna()
    both = pd.concat([txf_d, twn_d], axis=1, join="inner").dropna()
    both.columns = ["txf", "twn"]
    # 排除換月日（TWN 接縫）
    fm = pd.read_csv("data/sgx/twn/twn_frontmonth.csv", parse_dates=["date"]).set_index("date")["front_month"]
    roll_days = set(pd.Timestamp(d).normalize() for d in fm.index[fm != fm.shift(1)])
    both = both.drop(both.index[both.index.normalize().isin(roll_days)])

    fx_map = fx.reindex(both.index.normalize().unique(), method="ffill")
    fx_hist = both.index.normalize().map(fx_map).values
    spread = np.log(both.txf) - np.log(both.twn) - W_COEF * np.log(fx_hist)
    return {
        "asof": str(both.index[-1].date()),
        "mean": float(spread.rolling(WINDOW).mean().iloc[-1]),
        "std": float(spread.rolling(WINDOW).std().iloc[-1]),
    }


def fetch_twn_price() -> dict:
    for sym in ["TWN-Z26.SI", "TWN-X26.SI", "TWN-H27.SI", "TWN-F27.SI"]:
        try:
            h = yf.Ticker(sym).history(period="1d", interval="1m", timeout=15)
            if len(h):
                return {"twn_sym": sym, "twn_price": float(h.Close.iloc[-1])}
        except Exception:
            continue
    return {}


def load_day_closes():
    """載入台指期與富台指「最近日盤收盤價」，供夜盤估算富台指用。

    yfinance 的富台指「只有日盤（到 13:50）」，夜盤會凍結 → 用
    「富台指日盤收盤 × (台指期現價 / 台指期日盤收盤)」估算富台指夜盤價。
    """
    try:
        txf = pd.read_csv("data/intraday/TXF_1min.csv", parse_dates=["time"]).set_index("time")["close"]
        twn = pd.read_csv("data/sgx/twn/twn_1min.csv", parse_dates=["ts"]).set_index("ts")["close"]
    except Exception:
        return None, None
    txf_day = txf[(txf.index.hour >= 8) & (txf.index.hour < 14)]
    twn_day = twn[(twn.index.hour >= 8) & (twn.index.hour < 14)]
    # 對齊：TXF（每日更新）與 TWN（SGX tick 隔日才出）日期可能不同，
    # 取「兩者都有日盤資料」的最近一天，避免基準錯配算出假價差。
    common = set(txf_day.index.normalize()) & set(twn_day.index.normalize())
    if not common:
        return None, None
    last_day = max(common)
    txf_close = float(txf_day[txf_day.index.normalize() == last_day].iloc[-1])
    twn_close = float(twn_day[twn_day.index.normalize() == last_day].iloc[-1])
    return txf_close, twn_close


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--minutes", type=int, default=0)
    args = ap.parse_args()

    baseline = load_baseline()
    print(f"baseline: asof={baseline['asof']} mean={baseline['mean']:.4f} std={baseline['std']:.4f}")

    txf_day_close, twn_day_close = load_day_closes()
    print(f"日盤收盤基準：TXF={txf_day_close} TWN={twn_day_close}（夜盤估算富台指用）")
    fx_daily = load_fx_daily()  # 供 step() 的 FX 快取回退

    load_dotenv(".env")
    import shioaji as sj
    api = sj.Shioaji()
    api.login(api_key=os.environ["SJ_API_KEY"].strip(), secret_key=os.environ["SJ_SEC_KEY"].strip())
    txf = api.contracts.futures("TXF")[0]
    print(f"TXF 近月 = {txf.code}")

    txf_latest = {}
    @api.on_bidask_fop_v1()
    def on_fop(bidask):
        if bidask.code == txf.code and len(bidask.bid_price) and bidask.bid_price[0]:
            txf_latest["bid"] = float(bidask.bid_price[0])
            txf_latest["ask"] = float(bidask.ask_price[0])
            txf_latest["ts"] = datetime.now().isoformat(timespec="seconds")
    api.subscribe(txf, quote_type=sj.QuoteType.BidAsk)
    time.sleep(3)

    pos = load_position()
    print(f"目前倉位：{pos['state']}")

    def step():
        twn = fetch_twn_price()
        try:
            fx_now = yf.Ticker("TWD=X").fast_info.last_price
        except Exception:
            fx_now = None
        if fx_now is None:  # yfinance 斷線 → 回退到日級 FX 快取最後一筆
            try:
                fx_now = float(fx_daily.iloc[-1])
            except Exception:
                fx_now = None
        bid = txf_latest.get("bid")
        ask = txf_latest.get("ask")
        now_dt = datetime.now()
        now = now_dt.isoformat(timespec="seconds")
        is_night = now_dt.hour >= 14 or now_dt.hour < 8
        if not bid or not fx_now:
            return
        if not is_night and not twn:  # 日盤需 yfinance TWN；夜盤用估算不需
            return
        # 只在「日收盤」（23:58~23:59）評估訊號，跟回測（日線）一致；其餘時間只收集資料
        is_daily_close = now_dt.hour == 23 and now_dt.minute >= 58
        txf_mid = (bid + ask) / 2
        # 富台指夜盤估算：yfinance 只有日盤（夜盤凍結在 13:50）→ 假訊號，
        # 夜盤時用「富台指日盤收盤 × (台指期現價 / 台指期日盤收盤)」估算。
        twn_est = False
        if is_night and txf_day_close and twn_day_close:
            twn_price = twn_day_close * (txf_mid / txf_day_close)
            twn_est = True
        else:
            twn_price = twn["twn_price"]
        # 匯率：加權係數 w=0.25（OpenClaw v3 六年掃描：w=0.25/W10 最優 Sharpe 1.6；
        # w=1 把「SGX 未定價的匯率變動」當背離訊號 → 深尾部 MDD -12%）
        spread = np.log(txf_mid) - np.log(twn_price) - W_COEF * np.log(float(fx_now))
        z = (spread - baseline["mean"]) / baseline["std"]

        # 倉位管理：只在「日收盤」評估訊號（一筆一筆做），跟回測（日線）一致
        state = pos["state"]
        signal = None
        if is_daily_close:
            if state == "flat":
                if z < -ENTRY_Z:
                    state = "long"; signal = f"🟢 買入訊號（做多價差）：Z={z:+.2f}"
                elif z > ENTRY_Z:
                    state = "short"; signal = f"🔴 買入訊號（做空價差）：Z={z:+.2f}"
            elif state == "long":
                if z >= -EXIT_HYST:
                    state = "flat"; signal = f"⚪ 平倉訊號（做多價差了結）：Z={z:+.2f}"
                elif pos.get("entry") and (spread - pos["entry"].get("spread", spread)) < -STOP_PCT:
                    state = "flat"; signal = f"⛔ 停損訊號（做多價差，-3% 安全網）"
            elif state == "short":
                if z <= EXIT_HYST:
                    state = "flat"; signal = f"⚪ 平倉訊號（做空價差了結）：Z={z:+.2f}"
                elif pos.get("entry") and (pos["entry"].get("spread", spread) - spread) < -STOP_PCT:
                    state = "flat"; signal = f"⛔ 停損訊號（做空價差，-3% 安全網）"

            if signal:
                pos["state"] = state
                pos["entry"] = {"ts": now, "z": round(float(z), 3), "spread": round(float(spread), 5),
                                "txf": round(txf_mid, 1), "twn": round(twn_price, 1)}
                pos["ts"] = now
                save_position(pos)
                msg = (f"{signal}\nTXF={txf_mid:.0f} TWN={twn_price:.1f}{'(估)' if twn_est else ''} "
                       f"價差={float(spread):.4f}")
                send_telegram(msg)  # 通知「你」

        # 寫最新狀態（含心跳，供 agent/watchdog 讀）
        res = {
            "ts": now, "heartbeat": now,
            "txf_code": txf.code, "txf_mid": round(txf_mid, 1),
            "twn_sym": twn.get("twn_sym"), "twn_price": round(twn_price, 1),
            "twn_est": twn_est,
            "usdtwd": round(float(fx_now), 4), "spread": round(float(spread), 5),
            "z": round(float(z), 3), "position": state, "signal": signal,
        }
        OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
        OUT_JSON.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

        first = not OUT_CSV.exists()
        OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
        with open(OUT_CSV, "a", encoding="utf-8") as f:
            if first:
                f.write(",".join(res.keys()) + "\n")
            f.write(",".join("" if v is None else str(v) for v in res.values()) + "\n")

        tag = {"flat": "觀望", "long": "持多價差", "short": "持空價差"}[state]
        print(f"[{now}] TXF={txf_mid:.0f} TWN={twn_price:.1f}{'(估)' if twn_est else ''} Z={z:+.2f} → {tag}")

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
