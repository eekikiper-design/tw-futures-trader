#!/usr/bin/env python3
"""即時觀察器：同步 basis + 配對價差 z-score，每 60 秒記錄到 CSV。"""

from __future__ import annotations

import argparse
import csv
import os
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
from dotenv import load_dotenv

STOCKS = [  # (現股, 期貨碼) 供 basis
    ("2330", "CDFR1"), ("2454", "DVFR1"), ("2317", "DHFR1"), ("2382", "DKFR1"),
    ("2882", "CKFR1"), ("2881", "CEFR1"), ("1101", "DFFR1"), ("2002", "CBFR1"),
]
PAIRS = [  # (A期貨碼, B期貨碼, 名稱)
    ("CEFR1", "CKFR1", "富邦金-國泰金"),
    ("DFFR1", "DYFR1", "台泥-亞泥"),
    ("CBFR1", "FBFR1", "中鋼-東鋼"),
    ("DHFR1", "DKFR1", "鴻海-廣達"),
]

# 期貨 master code（前3字元）→ 股票代碼
MASTER_TO_SYMBOL = {
    "CDF": "2330", "DVF": "2454", "DHF": "2317", "DKF": "2382",
    "CKF": "2882", "CEF": "2881", "DFF": "1101", "CBF": "2002",
    "DYF": "1102", "FBF": "2006",
}


def load_futures() -> dict[str, pd.Series]:
    d = {}
    for p in Path("data/taifex/continuous").glob("*.csv"):
        df = pd.read_csv(p, usecols=["date", "adj_close"], parse_dates=["date"]).dropna(subset=["adj_close"])
        if not df.empty:
            d[p.stem] = df.set_index("date")["adj_close"]
    return d


def pair_stats(futures, a, b):
    # a, b 是期貨碼（如 CEFR1），先轉成股票代碼（CEF → 2881）
    sa = MASTER_TO_SYMBOL.get(a[:-2], a[:-2])
    sb = MASTER_TO_SYMBOL.get(b[:-2], b[:-2])
    if sa not in futures or sb not in futures:
        return None
    la = np.log(futures[sa].replace(0, np.nan).dropna())
    lb = np.log(futures[sb].replace(0, np.nan).dropna())
    idx = la.index.intersection(lb.index)
    la, lb = la.loc[idx], lb.loc[idx]
    is_mask = idx <= "2021-12-31"
    beta = np.polyfit(lb[is_mask], la[is_mask], 1)[0]
    spread = la - beta * lb
    return beta, spread[is_mask].mean(), spread[is_mask].std()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=int, default=390)
    ap.add_argument("--out", type=str, default=None, help="輸出檔（預設帶日期，避免覆寫）")
    args = ap.parse_args()
    load_dotenv(".env")
    import shioaji as sj
    from shioaji import BidAskFOPv1, BidAskSTKv1

    api = sj.Shioaji()
    api.login(api_key=os.environ["SJ_API_KEY"].strip(), secret_key=os.environ["SJ_SEC_KEY"].strip())
    futures = load_futures()
    pair_info = {}
    for a, b, name in PAIRS:
        s = pair_stats(futures, a, b)
        if s:
            pair_info[(a, b)] = {"name": name, "beta": s[0], "mean": s[1], "std": s[2]}
    # key: 現股用代碼(如 2330)、期貨用 master code(前3字元，如 CDF)，
    # 跨換月（CDFR1/CDFL6）都用前3字元對照，避免代碼不一致
    latest = {}

    @api.on_bidask_fop_v1()
    def on_fop(bidask: BidAskFOPv1):
        if len(bidask.bid_price) and len(bidask.ask_price) and bidask.bid_price[0] and bidask.ask_price[0]:
            latest[bidask.code[:3]] = {"bid1": float(bidask.bid_price[0]), "ask1": float(bidask.ask_price[0])}

    @api.on_bidask_stk_v1()
    def on_stk(bidask: BidAskSTKv1):
        if len(bidask.ask_price) and bidask.ask_price[0]:
            latest.setdefault(bidask.code, {})["ask1"] = float(bidask.ask_price[0])

    for sym, fc in STOCKS:
        stk = api.contracts.get(sym); fut = api.contracts.get(fc)
        if stk: api.subscribe(stk, quote_type=sj.QuoteType.BidAsk)
        if fut: api.subscribe(fut, quote_type=sj.QuoteType.BidAsk)
    for a, b, _ in PAIRS:
        for c in (a, b):
            f = api.contracts.get(c)
            if f: api.subscribe(f, quote_type=sj.QuoteType.BidAsk)

    if args.out is None:
        args.out = f"data/intraday/realtime_observer_{datetime.now().strftime('%Y%m%d')}.csv"
    out = Path(args.out); out.parent.mkdir(parents=True, exist_ok=True)
    print(f"開始記錄，寫入 {out}")
    with open(out, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ts", "type", "key", "val1", "val2"])
        f.flush()
        for _ in range(args.minutes):
            time.sleep(60)
            ts = datetime.now().isoformat(timespec="seconds")
            # basis
            for sym, fc in STOCKS:
                s = latest.get(sym, {}); fq = latest.get(fc[:3], {})
                if "ask1" in s and "bid1" in fq:
                    basis = (fq["bid1"] - s["ask1"]) / s["ask1"]
                    w.writerow([ts, "basis", sym, s["ask1"], round(basis, 5)])
            # pairs z-score
            for (a, b), info in pair_info.items():
                fa = latest.get(a[:3], {}); fb = latest.get(b[:3], {})
                if "bid1" in fa and "ask1" in fa and "bid1" in fb and "ask1" in fb:
                    ma = (fa["bid1"] + fa["ask1"]) / 2
                    mb = (fb["bid1"] + fb["ask1"]) / 2
                    spread = np.log(ma) - info["beta"] * np.log(mb)
                    z = (spread - info["mean"]) / info["std"]
                    w.writerow([ts, "pair", info["name"], round(spread, 4), round(z, 2)])
            f.flush()
    api.logout()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
