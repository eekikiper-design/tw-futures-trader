#!/usr/bin/env python3
"""籌碼集中 → 持有到法人轉賣 的完整回測（含成本、IS/OOS）。"""

from __future__ import annotations

import json
import os
import urllib.request

import numpy as np
import pandas as pd
from dotenv import load_dotenv

STOCKS = ["3661", "3017", "3533", "5269", "3406", "6510"]
COST = 0.006          # 來回成本 0.6%
MAX_HOLD = 60         # 最長持有天數
STOP = -0.08          # 停損 -8%
IS_END = "2022-12-31"


def fetch(ds, sid, s, e, token):
    url = f"https://api.finmindtrade.com/api/v4/data?dataset={ds}&data_id={sid}&start_date={s}&end_date={e}&token={token}"
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r).get("data", [])


def load_symbol(sym, token):
    inst = fetch("TaiwanStockInstitutionalInvestorsBuySell", sym, "2015-01-01", "2026-12-31", token)
    marg = fetch("TaiwanStockMarginPurchaseShortSale", sym, "2015-01-01", "2026-12-31", token)
    idf = pd.DataFrame(inst); mdf = pd.DataFrame(marg)
    if idf.empty:
        return None
    idf["net"] = idf.buy - idf.sell
    piv = idf.pivot_table(index="date", columns="name", values="net", aggfunc="sum").fillna(0)
    piv.index = pd.to_datetime(piv.index)
    trust = piv.get("Investment_Trust", pd.Series(0, index=piv.index))
    foreign = piv.get("Foreign_Investor", pd.Series(0, index=piv.index))
    mdf = mdf.set_index("date"); mdf.index = pd.to_datetime(mdf.index)
    margin = mdf["MarginPurchaseTodayBalance"] if "MarginPurchaseTodayBalance" in mdf.columns else pd.Series(dtype=float)
    spot = pd.read_csv(f"data/asof/prices_2015_2026/{sym}.csv", parse_dates=["date"]).set_index("date")["close"]
    idx = sorted(set(piv.index) & set(spot.index))
    f = pd.DataFrame({"trust": trust.reindex(idx).fillna(0), "foreign": foreign.reindex(idx).fillna(0),
                      "spot": spot.reindex(idx).ffill()})
    f["margin"] = margin.reindex(idx).ffill() if len(margin) else np.nan
    f["combined"] = f.foreign + f.trust
    return f


def simulate(f):
    # 進場：外資或投信連買3日 + 融資減3日
    tb = f.trust > 0; fb = f.foreign > 0
    tbuy = tb & tb.shift(1) & tb.shift(2)
    fbuy = fb & fb.shift(1) & fb.shift(2)
    mdec = (f.margin < f.margin.shift(1)) & (f.margin.shift(1) < f.margin.shift(2))
    entry = ((tbuy | fbuy) & mdec).values
    # 出場：法人(外資+投信)連賣2日
    sell = (f.combined < 0) & (f.combined.shift(1) < 0)
    n = len(f)
    spot = f.spot.values
    trades = []
    i = 0
    while i < n - 1:
        if entry[i] and i + 1 < n:
            buy_px = spot[i + 1]  # 訊號次日買進
            exit_i = min(i + MAX_HOLD, n - 1)
            for j in range(i + 1, min(i + MAX_HOLD, n)):
                if sell.iloc[j] or spot[j] / buy_px - 1 <= STOP:
                    exit_i = j; break
            sell_px = spot[exit_i]
            ret = sell_px / buy_px - 1 - COST
            trades.append((f.index[i], f.index[exit_i], ret, buy_px, sell_px))
            i = exit_i + 1
        else:
            i += 1
    return pd.DataFrame(trades, columns=["entry_date", "exit_date", "ret", "buy", "sell"])


def perf(trades, label):
    if len(trades) == 0:
        print(f"{label}: 無交易"); return
    r = trades.ret
    eq = (1 + r).cumprod()
    mdd = (eq / eq.cummax() - 1).min()
    win = np.mean(r > 0)
    pf = r[r > 0].sum() / abs(r[r < 0].sum()) if (r < 0).any() else np.inf
    years = len(r) / 250
    sharpe = r.mean() / r.std(ddof=1) * np.sqrt(250) if r.std(ddof=1) > 0 else 0
    print(f"{label}: n={len(trades)} 勝率={win:.0%} 平均={r.mean():+.2%} PF={pf:.2f} MDD={mdd:.1%} 年化Sharpe={sharpe:.2f}")


def main() -> int:
    load_dotenv(".env")
    token = os.environ.get("FINMIND_TOKEN", "")
    all_trades = []
    for sym in STOCKS:
        f = load_symbol(sym, token)
        if f is None:
            continue
        t = simulate(f)
        all_trades.append(t)
    trades = pd.concat(all_trades).sort_values("entry_date")
    trades.to_csv("reports/signal2_strategy_trades.csv", index=False)
    is_ = trades[trades.entry_date <= IS_END]
    oos = trades[trades.entry_date > IS_END]
    print(f"=== 籌碼集中→法人轉賣 策略（成本{COST:.1%}，6檔中小型龍頭）===")
    perf(is_, "IS  2015~2022")
    perf(oos, "OOS 2023~2026")
    perf(trades, "全部")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
