#!/usr/bin/env python3
"""即時 basis 記錄器：訂閱現股 + 個股期貨五檔，每分鐘記錄「同步正價差」到 CSV。

同步正價差 = (期貨 Bid1 − 現股 Ask1) / 現股 Ask1（吃單方向，無 15 分鐘錯位）。
用法：python scripts/realtime_basis_logger.py --minutes 390
"""

from __future__ import annotations

import argparse
import csv
import os
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv


WATCHLIST = [  # 流動性佳的權值股（含期貨碼）
    ("2330", "CDFR1"), ("2454", "DVFR1"), ("2317", "DHFR1"), ("2382", "DKFR1"),
    ("2882", "CKFR1"), ("2881", "CEFR1"), ("1101", "DFFR1"), ("2002", "CBFR1"),
]


def build_contract_map(api, wl):
    m = {}
    for sym, futcode in wl:
        stk = api.contracts.get(sym)
        fut = api.contracts.get(futcode)
        if stk and fut:
            m[fut.code] = sym
            m[sym] = sym  # 現股 code 就是 symbol
    return m


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=int, default=390)
    ap.add_argument("--out", type=str, default="data/intraday/realtime_basis.csv")
    args = ap.parse_args()
    load_dotenv(".env")
    import shioaji as sj
    from shioaji import BidAskFOPv1, BidAskSTKv1

    api = sj.Shioaji()
    api.login(api_key=os.environ["SJ_API_KEY"].strip(), secret_key=os.environ["SJ_SEC_KEY"].strip())
    latest = {}  # sym -> {stock_ask1, fut_bid1}
    fut_to_sym = {f: s for s, f in WATCHLIST}

    @api.on_bidask_stk_v1()
    def on_stk(bidask: BidAskSTKv1):
        if len(bidask.ask_price) and bidask.ask_price[0]:
            latest.setdefault(bidask.code, {})["stock_ask1"] = float(bidask.ask_price[0])

    @api.on_bidask_fop_v1()
    def on_fop(bidask: BidAskFOPv1):
        sym = fut_to_sym.get(bidask.code)
        if sym and len(bidask.bid_price) and bidask.bid_price[0]:
            latest.setdefault(sym, {})["fut_bid1"] = float(bidask.bid_price[0])

    for sym, futcode in WATCHLIST:
        stk = api.contracts.get(sym); fut = api.contracts.get(futcode)
        if stk: api.subscribe(stk, quote_type=sj.QuoteType.BidAsk)
        if fut: api.subscribe(fut, quote_type=sj.QuoteType.BidAsk)

    out = Path(args.out); out.parent.mkdir(parents=True, exist_ok=True)
    print(f"開始記錄即時 basis（每 60 秒），寫入 {out}")
    with open(out, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ts", "symbol", "stock_ask1", "fut_bid1", "basis_pct"])
        f.flush()
        for _ in range(args.minutes):
            time.sleep(60)
            for sym, d in latest.items():
                if "stock_ask1" in d and "fut_bid1" in d:
                    ask = d["stock_ask1"]
                    basis = (d["fut_bid1"] - ask) / ask
                    w.writerow([datetime.now().isoformat(timespec="seconds"), sym, ask, d["fut_bid1"], round(basis, 5)])
            f.flush()
    api.logout()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
