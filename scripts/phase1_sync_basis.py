#!/usr/bin/env python3
"""Phase 1：同步 basis 驗證。抓 1分K → 13:20 同步切片 → 對比日線 basis，量化 phantom。"""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
import shioaji as sj


def fetch_1min(api, contract, start, end) -> pd.DataFrame:
    kb = api.kbars(contract=contract, start=start, end=end)
    df = pd.DataFrame({"time": pd.to_datetime(kb.ts), "close": kb.Close})
    df = df[(df.time.dt.time >= pd.Timestamp("09:00").time()) & (df.time.dt.time <= pd.Timestamp("13:30").time())]
    return df


def snapshot_13_20(df) -> pd.Series:
    m = df[(df.time.dt.hour == 13) & (df.time.dt.minute == 20)].copy()
    m["d"] = m.time.dt.date
    return m.groupby("d").close.last()


def main() -> int:
    load_dotenv(".env")
    api = sj.Shioaji()
    api.login(api_key=os.environ["SJ_API_KEY"].strip(), secret_key=os.environ["SJ_SEC_KEY"].strip())

    start, end = "2026-10-20", "2026-11-18"
    pairs = [("2330", "CDFR1"), ("2454", "DVFR1")]
    daily = pd.read_csv("data/taifex/front/front_month.csv", parse_dates=["date"], dtype={"symbol": str})
    spot_daily = {}
    for p in Path("data/asof/prices_2015_2026").glob("*.csv"):
        d = pd.read_csv(p, usecols=["date", "close"], parse_dates=["date"])
        spot_daily[p.stem] = d.set_index("date")["close"]
    spot_daily = pd.DataFrame(spot_daily).sort_index()

    for sym, futcode in pairs:
        stk = api.contracts.get(sym)
        fut = api.contracts.get(futcode)
        if stk is None or fut is None:
            print(f"{sym}: contract missing (stk={stk}, fut={fut})")
            continue
        s1 = fetch_1min(api, stk, start, end)
        f1 = fetch_1min(api, fut, start, end)
        ss = snapshot_13_20(s1); fs = snapshot_13_20(f1)
        sync = (fs - ss).dropna()
        sync.index = pd.to_datetime(sync.index)
        ss.index = pd.to_datetime(ss.index)
        sync_pct = sync / ss.reindex(sync.index)
        # 日線 basis
        d = daily[daily.symbol == sym].set_index("date").sort_index()
        s = spot_daily[sym].reindex(d.index).ffill()
        daily_basis = (d.front_close - s).dropna()
        daily_pct = daily_basis / s.reindex(daily_basis.index)
        common = sync_pct.index.intersection(daily_pct.index)
        print(f"\n=== {sym}（{start} ~ {end}，{len(common)} 天同步比對）===")
        print(f"  同步 basis（13:20）：mean {sync_pct[common].mean():+.3%}  std {sync_pct[common].std():.3%}  max {sync_pct[common].max():+.3%}")
        print(f"  日線 basis（收盤）：mean {daily_pct[common].mean():+.3%}  std {daily_pct[common].std():.3%}  max {daily_pct[common].max():+.3%}")
        print(f"  日線 std / 同步 std = {daily_pct[common].std()/sync_pct[common].std():.2f}x（phantom 放大倍數）")
        print(f"  >0.6% 天數：同步 {(sync_pct[common]>0.006).sum()} / 日線 {(daily_pct[common]>0.006).sum()}")
        # 存同步切片
        out = Path(f"data/intraday/{sym}_sync_basis.csv")
        pd.DataFrame({"date": common, "sync_basis_pct": sync_pct[common].values, "daily_basis_pct": daily_pct[common].values}).to_csv(out, index=False)
    api.logout()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
