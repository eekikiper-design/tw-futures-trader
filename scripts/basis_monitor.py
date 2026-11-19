#!/usr/bin/env python3
"""期現基差即時監控（Shioaji）。

用法：
  python scripts/basis_monitor.py --dry-run          # 只列 watchlist，不需登入
  python scripts/basis_monitor.py --threshold 0.006  # 正式：訂閱五檔、即時算價差

訊號：正價差 = (期貨 Bid1 - 現股 Ask1) / 現股 Ask1 > threshold → 進場提醒
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd


def build_watchlist(window_days: int = 40, top_n: int = 30, asof=None) -> pd.DataFrame:
    front = pd.read_csv("data/taifex/front/front_month.csv", parse_dates=["date", "expiry"], dtype={"symbol": str})
    latest = pd.Timestamp(asof) if asof else front.date.max()
    near = front[front.date == latest].copy()
    near["T"] = (near.expiry - near.date).dt.days
    near = near[(near["T"] >= 1) & (near["T"] <= window_days)]
    # 依流動性/近結算排序，取前 N
    near = near.sort_values("T").head(top_n)
    return near[["symbol", "contract", "expiry", "front_close", "T"]]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--threshold", type=float, default=0.006)
    ap.add_argument("--window", type=int, default=40)
    ap.add_argument("--top-n", type=int, default=30)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    wl = build_watchlist(args.window, args.top_n)
    print(f"近 {args.window} 日結算的 watchlist（{len(wl)} 檔，取近結算前 {args.top_n}）:")
    print(wl.to_string(index=False))

    if args.dry_run:
        print("\n[dry-run] 未登入，僅顯示 watchlist。正式執行需 Shioaji 正式權限。")
        return 0

    import os
    from dotenv import load_dotenv
    load_dotenv(".env")
    import shioaji as sj
    from shioaji import BidAskFOPv1, BidAskSTKv1

    api = sj.Shioaji()
    key = os.environ.get("SJ_API_KEY", "").strip()
    sec = os.environ.get("SJ_SEC_KEY", "").strip()
    if not key or not sec:
        print("缺少 SJ_API_KEY / SJ_SEC_KEY")
        return 1
    api.login(api_key=key, secret_key=sec)

    # 訂閱：現股 + 個股期貨 五檔
    latest_bidask = {}  # symbol -> {'stock_ask1','fut_bid1'}

    @api.on_bidask_stk_v1()
    def on_stk(bidask: BidAskSTKv1):
        code = bidask.code
        if len(bidask.ask_price) and bidask.ask_price[0]:
            latest_bidask.setdefault(code, {})["stock_ask1"] = float(bidask.ask_price[0])

    @api.on_bidask_fop_v1()
    def on_fop(bidask: BidAskFOPv1):
        code = bidask.code  # 契約碼，如 CDF
        if len(bidask.bid_price) and bidask.bid_price[0]:
            # 契約碼 → symbol 對照
            sym = contract_to_symbol.get(code)
            if sym:
                latest_bidask.setdefault(sym, {})["fut_bid1"] = float(bidask.bid_price[0])
                check_signal(sym)

    def check_signal(sym):
        d = latest_bidask.get(sym, {})
        if "stock_ask1" in d and "fut_bid1" in d:
            ask1 = d["stock_ask1"]
            basis = (d["fut_bid1"] - ask1) / ask1
            if basis > args.threshold:
                print(f"[訊號] {sym} 正價差 {basis:.2%} > {args.threshold:.2%}（現股Ask1={ask1}, 期貨Bid1={d['fut_bid1']}）")

    # symbol -> 契約碼對照
    contract_to_symbol = {r.contract: r.symbol for r in wl.itertuples()}
    for r in wl.itertuples():
        stk = api.contracts.get(str(r.symbol))
        fut = api.contracts.get(str(r.contract))
        if stk:
            api.subscribe(stk, quote_type=sj.QuoteType.BidAsk)
        if fut:
            api.subscribe(fut, quote_type=sj.QuoteType.BidAsk)

    print("訂閱完成，開始監控…（Ctrl+C 停止）")
    try:
        import time
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    api.logout()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
