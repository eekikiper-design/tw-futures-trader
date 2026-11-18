#!/usr/bin/env python3
"""期現基差套利「容量/進場次數」模型（無 lookahead，不含獲利）。

規則：
- 每筆 = 1 口標準個股期貨(2000股) + 等值現貨，持至該契約結算（1 個月）
- 進場訊號：roll 第一日的 basis（front_close - spot）/ spot > 門檻（非週期最大值）
- 每筆資金占用 = 現貨名目 + 期貨保證金 + 30% 緩衝
- 資金鎖住至結算，結算後釋放
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd


def load_data() -> tuple[pd.DataFrame, dict]:
    front = pd.read_csv("data/taifex/front/front_month.csv", parse_dates=["date", "expiry"], dtype={"symbol": str})
    margin = pd.read_csv("data/margin/stock_margining.csv", dtype={"underlying_code": str})
    margin_map = {str(r.underlying_code): float(r.initial_rate) for r in margin.itertuples()}
    return front, margin_map


def load_spot() -> pd.DataFrame:
    spot = {}
    for p in Path("data/asof/prices_2015_2026").glob("*.csv"):
        d = pd.read_csv(p, usecols=["date", "close"], parse_dates=["date"])
        spot[p.stem] = d.set_index("date")["close"]
    return pd.DataFrame(spot).sort_index()


def build_cycles(front, spot, margin_map) -> pd.DataFrame:
    rows = []
    for sym, g in front.groupby("symbol"):
        if sym not in spot.columns:
            continue
        s = spot[sym].reindex(g.date).ffill()
        g = g.assign(spot=s.values, basis=g.front_close.values - s.values)
        g = g.dropna(subset=["basis"]).sort_values("date")
        for (exp,), gg in g.groupby(["expiry"]):
            row = gg.iloc[0]  # roll 第一日（無 lookahead）
            px = row.spot
            if px <= 0:
                continue
            rows.append({
                "symbol": sym, "expiry": exp, "basis_pct": row.basis / px, "px": px,
                "capital": 2000 * px * (1 + margin_map.get(sym, 0.135) + 0.30),
            })
    return pd.DataFrame(rows).sort_values("expiry")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--capital", type=float, default=3_600_000)
    ap.add_argument("--threshold", type=float, default=0.003)
    args = ap.parse_args()

    front, margin_map = load_data()
    spot = load_spot()
    run_mini(args.capital, args.threshold)
    cyc = build_cycles(front, spot, margin_map)
    cyc["month"] = cyc.expiry.dt.to_period("M")
    C = args.capital; thr = args.threshold
    funded_per_month = []
    for m, g in cyc.groupby("month"):
        elig = g[g.basis_pct > thr].sort_values("basis_pct", ascending=False)
        used = 0.0; n = 0
        for _, r in elig.iterrows():
            if used + r.capital > C:
                break
            used += r.capital; n += 1
        funded_per_month.append({"month": m, "eligible": len(elig), "funded": n, "used": used})
    fm = pd.DataFrame(funded_per_month)
    fm["year"] = fm.month.astype(str).str[:4].astype(int)
    years = (cyc.expiry.max() - cyc.expiry.min()).days / 365.25
    print(f"資金={C:,.0f} 門檻 basis>{thr:.2%}（roll 第一日，無 lookahead）")
    print(f"每月合格中位 {fm.eligible.median():.0f}、實際進場中位 {fm.funded.median():.0f}、資金利用率中位 {fm.used.median()/C:.0%}")
    print(f"總可進場 {fm.funded.sum()} 次 / {years:.1f} 年 ≈ {fm.funded.sum()/years:.0f} 次/年")
    print("\n逐年（合格 vs 實際）:")
    print(fm.groupby('year').agg(eligible=('eligible','sum'), funded=('funded','sum')).to_string())
    return 0




def run_mini(capital: float, threshold: float) -> None:
    import pandas as pd
    front = pd.read_csv("data/taifex/front/front_month.csv", parse_dates=["date", "expiry"], dtype={"symbol": str})
    listing = pd.read_csv("data/taifex/mini_listing.csv", dtype={"underlying_code": str}, parse_dates=["first_date"])
    margin = pd.read_csv("data/margin/stock_margining.csv", dtype={"underlying_code": str})
    mini_margin = {str(r.underlying_code): float(r.initial_rate) for r in margin[margin["name"].str.contains("小型", na=False)].itertuples()}
    spot = load_spot()
    rows = []
    for sym, g in front.groupby("symbol"):
        if sym not in spot.columns or sym not in set(listing.underlying_code):
            continue
        first = listing[listing.underlying_code == sym].first_date.iloc[0]
        g = g[g.date >= first]  # point-in-time：掛牌後才可交易
        if g.empty:
            continue
        s = spot[sym].reindex(g.date).ffill()
        g = g.assign(spot=s.values, basis=g.front_close.values - s.values).dropna(subset=["basis"]).sort_values("date")
        for (exp,), gg in g.groupby(["expiry"]):
            row = gg.iloc[0]
            px = row.spot
            if px <= 0:
                continue
            rows.append({
                "symbol": sym, "expiry": exp, "basis_pct": row.basis / px, "px": px,
                "capital": 100 * px * (1 + mini_margin.get(sym, 0.135) + 0.30),
            })
    cyc = pd.DataFrame(rows).sort_values("expiry")
    cyc["month"] = cyc.expiry.dt.to_period("M")
    fm = []
    for m, g in cyc.groupby("month"):
        elig = g[g.basis_pct > threshold].sort_values("basis_pct", ascending=False)
        used = 0.0; n = 0
        for _, r in elig.iterrows():
            if used + r.capital > capital:
                break
            used += r.capital; n += 1
        fm.append({"month": m, "eligible": len(elig), "funded": n, "used": used})
    fm = pd.DataFrame(fm)
    fm["year"] = fm.month.astype(str).str[:4].astype(int)
    years = (cyc.expiry.max() - cyc.expiry.min()).days / 365.25
    print(f"\n=== 小型期貨(100股) 容量模型 ===  資金={capital:,.0f} 門檻>{threshold:.2%}")
    print(f"可交易檔數={cyc.symbol.nunique()}，起始 {cyc.expiry.min().date()} ~ {cyc.expiry.max().date()}")
    print(f"每筆資金占用中位 {cyc.capital.median():,.0f} 元")
    print(f"每月合格中位 {fm.eligible.median():.0f}、實際進場中位 {fm.funded.median():.0f}、利用率中位 {fm.used.median()/capital:.0%}")
    print(f"總可進場 {fm.funded.sum()} 次 / {years:.1f} 年 ≈ {fm.funded.sum()/years:.0f} 次/年")
    print(fm.groupby('year').agg(eligible=('eligible','sum'), funded=('funded','sum')).to_string())


if __name__ == "__main__":
    raise SystemExit(main())
