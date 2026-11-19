#!/usr/bin/env python3
"""全 universe 特徵工程：每檔個股的 法人增減持 領先/同期 相關性。"""

from __future__ import annotations

import json
import os
import time
import urllib.request

import numpy as np
import pandas as pd
from dotenv import load_dotenv


def fetch(ds, sid, s, e, token):
    url = f"https://api.finmindtrade.com/api/v4/data?dataset={ds}&data_id={sid}&start_date={s}&end_date={e}&token={token}"
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r).get("data", [])


def corr(a, b):
    a = pd.Series(a).astype(float); b = pd.Series(b).astype(float)
    m = a.notna() & b.notna()
    return float(np.corrcoef(a[m], b[m])[0, 1]) if m.sum() > 60 else np.nan


def main() -> int:
    load_dotenv(".env")
    token = os.environ.get("FINMIND_TOKEN", "")
    symbols = sorted(pd.read_csv("data/taifex/front/front_month.csv", dtype={"symbol": str})["symbol"].unique())
    symbols = [s for s in symbols if s != "2330"]
    print(f"universe {len(symbols)} 檔（排除 2330）")
    rows = []
    for i, sym in enumerate(symbols):
        try:
            inst = pd.DataFrame(fetch("TaiwanStockInstitutionalInvestorsBuySell", sym, "2022-01-01", "2026-12-31", token))
            spot = pd.read_csv(f"data/asof/prices_2015_2026/{sym}.csv", parse_dates=["date"]).set_index("date")
            if inst.empty:
                continue
            inst["net"] = inst.buy - inst.sell
            net = inst.groupby("date")["net"].sum(); net.index = pd.to_datetime(net.index)
            idx = sorted(set(spot.index) & set(net.index))
            ret = spot["close"].reindex(idx).pct_change()
            ratio = net.reindex(idx) / spot["volume"].reindex(idx)
            rows.append({
                "symbol": sym,
                "n": len(idx),
                "corr_同期": corr(ret, ratio),
                "corr_領先1日": corr(ret, ratio.shift(1)),
                "corr_領先2日": corr(ret, ratio.shift(2)),
            })
        except Exception as e:
            print(f"{sym}: ERR {str(e)[:50]}")
        time.sleep(0.3)
        if (i + 1) % 50 == 0:
            print(f"進度 {i+1}/{len(symbols)}")
    out = pd.DataFrame(rows)
    out.to_csv("reports/feature_universe_corr.csv", index=False, encoding="utf-8-sig")
    valid = out.dropna(subset=["corr_領先1日"])
    print(f"\n完成 {len(out)} 檔，有效 {len(valid)} 檔")
    print(f"\n同期相關 分布：中位 {valid.corr_同期.median():+.3f}，P25 {valid.corr_同期.quantile(.25):+.3f}，P75 {valid.corr_同期.quantile(.75):+.3f}")
    print(f"領先1日 分布：中位 {valid.corr_領先1日.median():+.3f}，P25 {valid.corr_領先1日.quantile(.25):+.3f}，P75 {valid.corr_領先1日.quantile(.75):+.3f}")
    print(f"\n領先1日 相關 > 0.05（真先行候選）的檔數：{(valid.corr_領先1日 > 0.05).sum()}")
    print("\nTop 15 領先1日（法人最「先行」的個股）：")
    print(valid.sort_values("corr_領先1日", ascending=False).head(15).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
