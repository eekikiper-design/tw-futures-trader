#!/usr/bin/env python3
"""回踩短線 即時訊號記錄器（paper trading 觀察）。

策略：早盤回踩 ≥0.5% → 反彈 +0.1% 確認 → 買 → 停損 -1% → 移動停利軌0.8%。
輸出 data/intraday/realtime_pullback.csv（事件流水）。
"""

from __future__ import annotations

import argparse
import csv
import os
import time
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

WATCH = [("2330", "CDFR1"), ("2317", "DHFR1"), ("2382", "DKFR1"), ("2454", "DVFR1")]
PULLBACK = 0.005
CONFIRM = 0.001
STOP = 0.01
TRAIL = 0.008


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=int, default=390)
    ap.add_argument("--out", type=str, default=None, help="輸出檔（預設帶日期，避免覆寫）")
    args = ap.parse_args()
    load_dotenv(".env")
    import shioaji as sj
    from shioaji import BidAskFOPv1

    api = sj.Shioaji()
    api.login(api_key=os.environ["SJ_API_KEY"].strip(), secret_key=os.environ["SJ_SEC_KEY"].strip())
    # 解析契約代碼（R1 → 實際近月，如 CDFR1 → CDFL6），狀態機 key 用解析後代碼
    fut_to_sym = {}
    for sym, fut_r1 in WATCH:
        c = api.contracts.get(fut_r1)
        fut_to_sym[(c.code if c else fut_r1)[:3]] = sym  # master code 前3字元
    S = {code: {"sym": sym, "state": "idle", "open": None, "morning_low": None,
                "entry": None, "peak": None, "stop": None} for code, sym in fut_to_sym.items()}
    if args.out is None:
        args.out = f"data/intraday/realtime_pullback_{datetime.now().strftime('%Y%m%d')}.csv"
    out = Path(args.out); out.parent.mkdir(parents=True, exist_ok=True)
    f = open(out, "a", newline="", encoding="utf-8")
    w = csv.writer(f)
    w.writerow(["ts", "symbol", "event", "price", "note"])

    def log(sym, event, price, note=""):
        w.writerow([datetime.now().isoformat(timespec="seconds"), sym, event, round(price, 2) if price else "", note])
        f.flush()

    @api.on_bidask_fop_v1()
    def on_fop(ba: BidAskFOPv1):
        sym = fut_to_sym.get(ba.code[:3])
        if sym is None or not ba.bid_price or not ba.ask_price:
            return
        if not ba.bid_price[0] or not ba.ask_price[0]:
            return
        mid = (float(ba.bid_price[0]) + float(ba.ask_price[0])) / 2
        st = S[ba.code[:3]]
        now = datetime.now().time()
        # 開盤價 = 08:45 後第一筆
        if st["open"] is None and now >= datetime.strptime("08:45", "%H:%M").time():
            st["open"] = mid
            log(sym, "OPEN", mid)
        if st["open"] is None:
            return
        # 前 2 小時追蹤早晨低點
        if now <= datetime.strptime("10:45", "%H:%M").time():
            st["morning_low"] = mid if st["morning_low"] is None else min(st["morning_low"], mid)
        # 進場判斷（回踩 → 反彈確認）
        if st["state"] == "idle" and st["morning_low"] is not None:
            if st["morning_low"] < st["open"] * (1 - PULLBACK):
                entry = st["morning_low"] * (1 + CONFIRM)
                if mid >= entry:
                    st["state"] = "entered"; st["entry"] = entry; st["peak"] = mid
                    st["stop"] = entry * (1 - STOP)
                    log(sym, "BUY_SIGNAL", entry, f"回踩低{st['morning_low']:.2f} 開盤{st['open']:.2f}")
        # 持倉：移動停利
        if st["state"] == "entered":
            st["peak"] = max(st["peak"], mid)
            st["stop"] = max(st["stop"], st["peak"] * (1 - TRAIL))
            if mid <= st["stop"]:
                log(sym, "EXIT_SIGNAL", mid, f"進{st['entry']:.2f} 出{mid:.2f} 報酬{(mid/st['entry']-1):+.2%}")
                st["state"] = "exited"
        # 13:45 強制出場
        if st["state"] == "entered" and now >= datetime.strptime("13:40", "%H:%M").time():
            log(sym, "EOD_EXIT", mid, f"進{st['entry']:.2f} 出{mid:.2f} 報酬{(mid/st['entry']-1):+.2%}")
            st["state"] = "exited"

    for sym, fut in WATCH:
        c = api.contracts.get(fut)
        if c:
            api.subscribe(c, quote_type=sj.QuoteType.BidAsk)
    print(f"開始記錄回踩訊號（{len(WATCH)} 檔期貨），寫入 {out}")
    for _ in range(args.minutes):
        time.sleep(60)
    api.logout()
    f.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
