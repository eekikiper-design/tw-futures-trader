#!/usr/bin/env python3
"""台指期(TXF) vs 富台指(TWN) 價差即時監控（PAPER，不下單）。

資料源：
  - 富台指 TWN：yfinance 1 分鐘（輪詢，可能延遲；契約 TWN-Z26.SI 等近月）
  - 富台指 proxy：FLTW（美股即時，交叉驗證）
  - 台指期 TXF 夜盤：Shioaji（即時；需先登入）
  - 匯率 USD/TWD：yfinance

訊號（優化後指標）：Z-score，進場 |Z|>2、出場 Z=±0.5（滯後）、10 日窗。

輸出：data/sgx/spread_monitor.csv（每分鐘 append）
      reports/sgx/spread_signal.json（最新狀態，供 Telegram/看板讀取）

用法：
  python scripts/monitor_spread.py --once          # 只抓一次，印現況
  python scripts/monitor_spread.py --minutes 390   # 監控 390 分鐘
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

sys.path.insert(0, str(Path("src").resolve()))
from tw_futures.data.sgx_twn import load_twn_daily  # noqa: E402

OUT_CSV = Path("data/sgx/spread_monitor.csv")
OUT_JSON = Path("reports/sgx/spread_signal.json")

# 優化後指標參數
ENTRY_Z = 2.0      # 進場門檻（|Z| > 2）
EXIT_HYST = 0.5    # 出場滯後（|Z| < 0.5）
WINDOW = 10        # 滾動窗（日）


def load_baseline() -> dict:
    """用歷史資料算「滾動均值/標準差」的基準，供即時 Z-score 對照。"""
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
    # 最近 10 日的均值/標準差（含今天前的歷史）
    mean = spread.rolling(WINDOW).mean().iloc[-1]
    std = spread.rolling(WINDOW).std().iloc[-1]
    return {
        "asof": str(both.index[-1].date()),
        "baseline_mean": float(mean),
        "baseline_std": float(std),
        "spread": spread,
    }


def fetch_twn_price() -> dict:
    """抓富台指（近月契約）最新價。"""
    # 試多個近月契約，取有資料的
    out = {}
    for sym in ["TWN-Z26.SI", "TWN-X26.SI", "TWN-H27.SI", "TWN-F27.SI"]:
        try:
            h = yf.Ticker(sym).history(period="1d", interval="1m")
            if len(h):
                out["twn_sym"] = sym
                out["twn_price"] = float(h.Close.iloc[-1])
                out["twn_ts"] = str(h.index[-1])
                break
        except Exception:
            continue
    return out


def fetch_fltw_price() -> dict:
    try:
        h = yf.Ticker("FLTW").history(period="1d", interval="1m")
        if len(h):
            return {"fltw_price": float(h.Close.iloc[-1]), "fltw_ts": str(h.index[-1])}
    except Exception:
        pass
    return {}


def compute_spread(twn_twd_price: float, txf_price: float, baseline: dict) -> dict:
    spread = np.log(txf_price) - np.log(twn_twd_price)
    z = (spread - baseline["baseline_mean"]) / baseline["baseline_std"]
    return {"spread": float(spread), "z": float(z)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--minutes", type=int, default=0)
    args = ap.parse_args()

    baseline = load_baseline()
    fx_now = yf.Ticker("TWD=X").fast_info.last_price

    def step():
        twn = fetch_twn_price()
        fltw = fetch_fltw_price()
        if not twn or not fx_now:
            print("抓不到 TWN 或匯率，跳過")
            return
        twn_twd = twn["twn_price"] * float(fx_now)
        # TXF 夜盤即時：這裡用 Shioaji（見下方 TODO），暫用「歷史最後收盤」佔位
        # TODO: 接 Shioaji 訂閱 TXF 夜盤 bid/ask
        txf_price = float(load_baseline()["spread"].iloc[-1])  # 佔位，待接即時
        res = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "twn_sym": twn.get("twn_sym"),
            "twn_price": twn.get("twn_price"),
            "fltw_price": fltw.get("fltw_price"),
            "usdtwd": float(fx_now),
            "twn_twd": round(twn_twd, 1),
            "txf_price": None,  # 待接 Shioaji
        }
        # 寫 CSV
        first = not OUT_CSV.exists()
        OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
        with open(OUT_CSV, "a", encoding="utf-8") as f:
            if first:
                f.write(",".join(res.keys()) + "\n")
            f.write(",".join("" if v is None else str(v) for v in res.values()) + "\n")
        # 寫訊號 JSON
        OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
        OUT_JSON.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[{res['ts']}] TWN({res['twn_sym']})={res['twn_price']} "
              f"FLTW={res.get('fltw_price')} USD/TWD={res['usdtwd']:.2f} "
              f"TWN台幣={res['twn_twd']}")

    if args.once:
        step()
    elif args.minutes > 0:
        for _ in range(args.minutes):
            step()
            time.sleep(60)
    else:
        print("請給 --once 或 --minutes N")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
