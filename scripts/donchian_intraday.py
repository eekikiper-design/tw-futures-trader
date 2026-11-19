#!/usr/bin/env python3
"""日內 Donchian 趨勢突破（TXF 5分K），含 0/1/2 tick 滑價對照。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


def load_5min(name="TXF") -> pd.DataFrame:
    df = pd.read_csv(f"data/intraday/{name}_1min.csv", parse_dates=["time"])
    df = df.set_index("time")
    o = df.close.resample("5min").first()
    h = df.close.resample("5min").max()
    l = df.close.resample("5min").min()
    c = df.close.resample("5min").last()
    out = pd.DataFrame({"open": o, "high": h, "low": l, "close": c}).dropna()
    return out.between_time("08:45", "13:45")


def donchian(df, entry=20, exit_=10, slip_ticks=0, tick=1.0) -> pd.Series:
    upper = df.high.rolling(entry).max().shift(1)
    lower = df.low.rolling(entry).min().shift(1)
    xl = df.low.rolling(exit_).min().shift(1)
    xh = df.high.rolling(exit_).max().shift(1)
    pos = 0; out = []
    for i in range(len(df)):
        c = df.close.iloc[i]; up = upper.iloc[i]; lo = lower.iloc[i]; e_l = xl.iloc[i]; e_h = xh.iloc[i]
        if pd.isna(up) or pd.isna(lo):
            out.append(0); continue
        if pos == 0:
            if c > up: pos = 1
            elif c < lo: pos = -1
        elif pos == 1 and c < e_l: pos = 0
        elif pos == -1 and c > e_h: pos = 0
        out.append(pos)
    pos = pd.Series(out, index=df.index)
    ret = pos.shift(1) * df.close.pct_change()
    turn = pos.diff().abs().fillna(pos.abs())
    cost = turn * (slip_ticks * tick / df.close)  # 滑價（tick 轉成報酬比例）
    return ret.fillna(0) - cost.fillna(0)


def perf(ret, label):
    r = ret.dropna()
    years = len(r) / 252
    sharpe = r.mean() / r.std(ddof=1) * np.sqrt(252) if r.std(ddof=1) > 0 else 0
    eq = (1 + r).cumprod(); mdd = (eq / eq.cummax() - 1).min()
    cagr = eq.iloc[-1] ** (1 / years) - 1 if years > 0 and eq.iloc[-1] > 0 else 0
    trades = int((r != 0).sum())
    print(f"{label}: n={trades} 年化={cagr:.1%} Sharpe={sharpe:.2f} MDD={mdd:.1%}")


def main() -> int:
    df = load_5min("TXF")
    print(f"TXF 5分K：{len(df)} 根，{df.index.min()} ~ {df.index.max()}\n")
    for entry, exit_ in [(20, 10), (55, 20), (10, 5)]:
        for slip in (0, 1, 2):
            r = donchian(df, entry, exit_, slip)
            perf(r, f"Donchian {entry}/{exit_} slip={slip}tick")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
