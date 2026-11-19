#!/usr/bin/env python3
"""正價差常態分布（初步：日線資料 + 三項修正）。

修正：1) 年化基差率 = basis/spot × 365/T（剔除 T≤2）
      2) 剔除除權息影響區間（用 point-in-time 除權息表）
      3) 用分位數 P50/P75/P90/P95（非標準差）
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


def load_spot() -> pd.DataFrame:
    spot = {}
    for p in Path("data/asof/prices_2015_2026").glob("*.csv"):
        d = pd.read_csv(p, usecols=["date", "close"], parse_dates=["date"])
        spot[p.stem] = d.set_index("date")["close"]
    return pd.DataFrame(spot).sort_index()


def stock_basis() -> pd.DataFrame:
    front = pd.read_csv("data/taifex/front/front_month.csv", parse_dates=["date", "expiry"], dtype={"symbol": str})
    spot = load_spot()
    div = pd.read_csv("data/contract_adj/point_in_time_dividends.csv", dtype={"stock_id": str})
    div["ex_date"] = pd.to_datetime(div.ex_date_cash.fillna(div.ex_date_stock), errors="coerce")
    rows = []
    for sym, g in front.groupby("symbol"):
        if sym not in spot.columns:
            continue
        s = spot[sym].reindex(g.date).ffill()
        g = g.assign(spot=s.values)
        g = g.dropna(subset=["spot"])
        g["basis_pct"] = (g.front_close - g.spot) / g.spot
        g["T"] = (g.expiry - g.date).dt.days
        g = g[g["T"] > 2]
        # 除權息影響：持有期間 [date, expiry] 內有該股除息日 → 標記
        ex = div[div.stock_id == sym].ex_date.dropna()
        for _, r in g.iterrows():
            crossing = ((ex >= r.date) & (ex <= r.expiry)).any()
            rows.append({"symbol": sym, "basis_pct": r.basis_pct, "dividend_crossing": bool(crossing)})
    return pd.DataFrame(rows)


def index_basis() -> pd.DataFrame:
    f = pd.read_csv("data/taifex/index/TX_front.csv", parse_dates=["date"])
    f = f[["date", "close", "expiry"]].dropna(); f["expiry"] = pd.to_datetime(f["expiry"])
    s = pd.read_csv("data/finmind/market/TAIEX_price.csv", parse_dates=["date"]).rename(columns={"close": "spot"})
    df = f.merge(s, on="date")
    df["basis_pct"] = (df.close - df.spot) / df.spot
    df["T"] = (df.expiry - df.date).dt.days
    df = df[df["T"] > 2]
    return df[["basis_pct"]]


def pct_table(s: pd.Series, name: str):
    q = [0.5, 0.75, 0.9, 0.95]
    vals = s.quantile(q)
    print(f"\n{name}（n={len(s)}）原始正價差分位數:")
    for qq in q:
        print(f"  P{int(qq*100):<2}: {vals[qq]:+.2%}")
    print(f"  正值佔比: {np.mean(s > 0):.1%}  正價差(可套利)樣本佔比(>0.6%): {np.mean(s > 0.006):.1%}")


def main() -> int:
    # 指數期貨 vs 現貨
    ib = index_basis()
    pct_table(ib["basis_pct"], "台指期 TX vs 加權指數")
    # 個股期貨：全部 vs 剔除除權息
    sb = stock_basis()
    pct_table(sb["basis_pct"], "個股期貨（全部）")
    clean = sb[~sb.dividend_crossing]["basis_pct"]
    pct_table(clean, "個股期貨（剔除除權息影響區間）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
