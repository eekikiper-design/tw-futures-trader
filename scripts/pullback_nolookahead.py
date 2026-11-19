#!/usr/bin/env python3
"""回踩短線「無前視」版：追蹤當下最低點，反彈確認才買（不用未來資料找最低點）。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

FUTS = ["2330", "2317", "2382", "2454"]
PULLBACK = 0.005
CONFIRM = 0.001
COST = 0.0006


def load_ohlc(sym):
    p = Path(f"data/intraday/{sym}_fut_1min.csv")
    if not p.exists():
        return None
    df = pd.read_csv(p, parse_dates=["time"]).set_index("time")
    o = df.close.resample("5min").ohlc().dropna()
    o.columns = ["open", "high", "low", "close"]
    return o.between_time("08:45", "13:45")


def no_lookahead_entry(g, open_, pullback, confirm):
    """無前視：逐根更新「當下最低點」，回踩後反彈 +0.1% 即買。"""
    running_low = float("inf")
    for j in range(len(g)):
        running_low = min(running_low, g.iloc[j]["low"])
        if running_low < open_ * (1 - pullback):
            entry = running_low * (1 + confirm)
            if g.iloc[j]["high"] >= entry:
                return j, entry
    return None, None


def trailing(bars, entry_idx, entry_px, initial_stop, trail):
    peak = entry_px
    stop_level = entry_px * (1 - initial_stop)
    for j in range(entry_idx, len(bars)):
        high = bars.iloc[j]["high"]; low = bars.iloc[j]["low"]
        peak = max(peak, high)
        stop_level = max(stop_level, peak * (1 - trail))
        if low <= stop_level:
            return stop_level / entry_px - 1
    return bars.iloc[-1]["close"] / entry_px - 1


def run(trail=0.008, initial_stop=0.01, years=(2021, 2022, 2023, 2024, 2025, 2026)):
    trades = []
    for sym in FUTS:
        ohlc = load_ohlc(sym)
        if ohlc is None:
            continue
        for d, g in ohlc.groupby(ohlc.index.date):
            if d.year not in years or len(g) < 55:
                continue
            g = g.iloc[:60]
            open_ = g.iloc[0]["open"]
            j, entry = no_lookahead_entry(g, open_, PULLBACK, CONFIRM)
            if j is None:
                continue
            ret = trailing(g, j, entry, initial_stop, trail)
            trades.append((d, ret - COST))
    return pd.DataFrame(trades, columns=["date", "ret"])


def report(df, label):
    if df.empty:
        print(f"{label}: 無交易"); return
    r = df.ret.values
    win = np.mean(r > 0)
    pf = r[r > 0].sum() / abs(r[r < 0].sum()) if (r < 0).any() else np.inf
    print(f"{label}: n={len(r)} 勝率={win:.0%} 平均={r.mean():+.3%} PF={pf:.2f}")


def main() -> int:
    for trail in [0.008, 0.005]:
        df = run(trail)
        is_ = df[df.date.apply(lambda x: x.year <= 2024)]
        oos = df[df.date.apply(lambda x: x.year >= 2025)]
        print(f"\n=== 移動停利 軌{trail:.1%}（無前視版）===")
        report(is_, "IS 2021~2024")
        report(oos, "OOS 2025~2026")
        report(df, "全部")
    # 完整指標（軌0.8%）
    df = run(0.008)
    r = df.ret.values
    daily = df.groupby("date")["ret"].sum().reindex(pd.date_range("2021-01-04", "2026-11-19", freq="B"), fill_value=0)
    sharpe = daily.mean() / daily.std(ddof=1) * np.sqrt(252) if daily.std() > 0 else 0
    eq = (1 + daily).cumprod()
    mdd = (eq / eq.cummax() - 1).min()
    print(f"\n無前視版 完整指標：Sharpe={sharpe:.2f} MDD={mdd:.1%} 每筆平均={r.mean():+.3%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
