#!/usr/bin/env python3
"""統一 1 分 K 採集器（日報複核第二軌的原始資料）。

- TXF：Shioaji `api.kbars`（TAIFEX 官方 1 分 K，近月契約）→ `data/intraday/TXF_1min.csv`（time,close）
- TWN：SGX `WEBPXTICK_DT.zip`（官方 tick → 聚合 1 分，重用 fetch_twn_minute）→ `data/sgx/twn/twn_1min.csv`

用法：
  python scripts/fetch_minute_1k.py --date 2026-12-24            # 補某一天
  python scripts/fetch_minute_1k.py --start 2026-12-22 --end 2026-12-24
每天 07:30 跑（日報複核 08:05 之前），補「昨天」即可讓複核 z/spread 同日比對。
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
TXF_OUT = ROOT / "data/intraday/TXF_1min.csv"
TWN_OUT = ROOT / "data/sgx/twn/twn_1min.csv"


def _sandbox_env() -> None:
    """DSH 沙箱：Shioaji 的 token pool 寫檔位置指到 workspace（同 margin_check）。"""
    ws = ROOT.parent / ".shioaji_env"
    for sub in ("home", "tmp", "localappdata", "appdata"):
        os.makedirs(ws / sub, exist_ok=True)
    os.environ["HOME"] = str(ws / "home")
    os.environ["USERPROFILE"] = str(ws / "home")
    os.environ["TMP"] = str(ws / "tmp")
    os.environ["TEMP"] = str(ws / "tmp")
    os.environ["LOCALAPPDATA"] = str(ws / "localappdata")
    os.environ["APPDATA"] = str(ws / "appdata")


# ---------------------------------------------------------------- TXF（Shioaji kbars）
def fetch_txf_day(api, day: date) -> list[tuple]:
    """抓一天的 TXF 1 分 K（近月契約），回傳 [(datetime, close)]。"""
    from tw_futures.monitor.executable import active_months, TAIPEI
    from tw_futures.monitor.shioaji_quote import monthly_txf
    sys.path.insert(0, str(ROOT / "src"))
    contracts = api.contracts.futures("TXF")
    catalog = monthly_txf(contracts)
    if not catalog:
        raise RuntimeError("TXF 無可用月契約")
    now_dt = datetime.combine(day, datetime.min.time(), tzinfo=TAIPEI)
    active = active_months([item[0] for item in catalog.values()], "TXF", now_dt)
    if not active:
        raise RuntimeError("TXF 無 active 近月")
    contract = catalog[active[0].code][1]
    start = datetime.combine(day, datetime.min.time()).strftime("%Y-%m-%d")
    end = datetime.combine(day + timedelta(days=1), datetime.min.time()).strftime("%Y-%m-%d")
    kb = api.kbars(contract=contract, start=start, end=end)
    ts = pd.to_datetime(kb.ts)
    if len(ts) == 0:
        return []
    closes = [float(c) for c in kb.Close]
    return [(t.to_pydatetime().replace(tzinfo=None), c) for t, c in zip(ts, closes)]


def append_txf(rows: list[tuple]) -> int:
    """append 至 TXF_1min.csv（time,close；依 ts 去重，只寫比末筆新的）。"""
    if not rows:
        return 0
    last = None
    if TXF_OUT.exists():
        with open(TXF_OUT, encoding="utf-8") as f:
            for line in f:
                if line.strip() and "," in line:
                    last = line.split(",", 1)[0]
    fresh = [(ts, c) for ts, c in sorted(rows) if last is None or ts.strftime("%Y-%m-%d %H:%M:%S") > last]
    if not fresh:
        return 0
    first = not TXF_OUT.exists()
    with open(TXF_OUT, "a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if first:
            w.writerow(["time", "close"])
        for ts, c in fresh:
            w.writerow([ts.strftime("%Y-%m-%d %H:%M:%S"), f"{c:.1f}"])
    return len(fresh)


# ---------------------------------------------------------------- TWN（SGX tick，重用 fetch_twn_minute）
def fetch_twn_day(day: date) -> int:
    from fetch_twn_minute import fetch_day as _fetch, aggregate  # 同目錄腳本
    day_str = day.strftime("%Y-%m-%d")
    rows = _fetch(day_str)
    if not rows:
        return 0
    bars = aggregate(rows)
    if not bars:
        return 0
    last = None
    if TWN_OUT.exists():
        with open(TWN_OUT, encoding="utf-8") as f:
            for line in f:
                if line.strip() and "," in line:
                    last = line.split(",", 1)[0]
    fresh = [b for b in bars if last is None or b[0].strftime("%Y-%m-%d %H:%M:%S") > last]
    if not fresh:
        return 0
    first = not TWN_OUT.exists()
    with open(TWN_OUT, "a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if first:
            w.writerow(["ts", "open", "high", "low", "close", "volume"])
        for ts, o, h, l, c, v in fresh:
            w.writerow([ts.strftime("%Y-%m-%d %H:%M:%S"), o, h, l, c, v])
    return len(fresh)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", nargs="+", default=None)
    ap.add_argument("--start", default=None)
    ap.add_argument("--end", default=None)
    args = ap.parse_args()

    if args.date:
        days = [datetime.strptime(d, "%Y-%m-%d").date() for d in args.date]
    elif args.start and args.end:
        s = datetime.strptime(args.start, "%Y-%m-%d").date()
        e = datetime.strptime(args.end, "%Y-%m-%d").date()
        days = [s + timedelta(days=i) for i in range((e - s).days + 1)]
    else:
        print("請給 --date 或 --start/--end")
        return 1

    # TXF：Shioaji（一次登入，逐日 kbars）
    txf_ok, txf_rows = 0, []
    try:
        _sandbox_env()
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
        import shioaji as sj
        api = sj.Shioaji()
        api.login(api_key=os.environ["SJ_API_KEY"].strip(),
                  secret_key=os.environ["SJ_SEC_KEY"].strip(), force_refresh=True)
        for day in days:
            try:
                rows = fetch_txf_day(api, day)
                n = append_txf(rows)
                txf_ok += n
                print(f"TXF {day}: {len(rows)} bars → 新增 {n}")
            except Exception as exc:
                print(f"TXF {day}: 失敗 {type(exc).__name__}: {exc}")
        api.logout()
    except Exception as exc:
        print(f"TXF: Shioaji 登入失敗 {type(exc).__name__}: {exc}")

    # TWN：SGX tick（逐日）
    twn_ok = 0
    for day in days:
        try:
            n = fetch_twn_day(day)
            twn_ok += n
            print(f"TWN {day}: 新增 {n}")
        except Exception as exc:
            print(f"TWN {day}: 失敗 {type(exc).__name__}: {exc}")

    print(f"\n完成：TXF 新增 {txf_ok} 根、TWN 新增 {twn_ok} 根")
    return 0


if __name__ == "__main__":
    sys.exit(main())
