#!/usr/bin/env python3
"""前視偏差拆解：多市場趨勢 ensemble 的 correct / leaked / oracle 三版本對照。

- correct = 訊號 shift(+1)（只用 t-1 前資訊，正確）
- leaked  = 訊號不 shift（用當日 close，原 bug）
- oracle  = 訊號 shift(-1)（偷看未來 1 日，不可行但量化天花板）
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from tw_futures.research.trend import load_market_frame, performance, portfolio_returns

MARKETS = ["TX", "TF", "XIF", "GTF"]


def raw_donchian(df, entry=55, exit=20):
    upper = df.high.rolling(entry, min_periods=entry).max().shift(1)
    lower = df.low.rolling(entry, min_periods=entry).min().shift(1)
    ex_low = df.low.rolling(exit, min_periods=exit).min().shift(1)
    ex_high = df.high.rolling(exit, min_periods=exit).max().shift(1)
    pos = 0; out = []
    for c, up, lo, xl, xh in zip(df.close, upper, lower, ex_low, ex_high):
        if pd.isna(up) or pd.isna(lo):
            out.append(0); continue
        if pos == 0:
            if c > up: pos = 1
            elif c < lo: pos = -1
        elif pos == 1 and c < xl:
            pos = 0
        elif pos == -1 and c > xh:
            pos = 0
        out.append(pos)
    return pd.Series(out, index=df.index, dtype=float)


def raw_signal(df):
    c = df.close
    s = (raw_donchian(df) + np.sign(c / c.shift(63) - 1) + np.sign(c / c.shift(126) - 1) + np.where(c.rolling(20).mean() > c.rolling(60).mean(), 1.0, -1.0)) / 4.0
    return s


def build_positions(df, shift):
    sig = raw_signal(df).shift(shift)
    vol = df.ret.rolling(20).std() * np.sqrt(252)
    scale = (0.15 / vol).clip(upper=1.0).shift(1).fillna(0.0)
    return (sig * scale).clip(-1.0, 1.0)


def report(net):
    oos = net.loc["2022-01-01":]
    f = performance(net); o = performance(oos)
    return f"full Sharpe={f['sharpe']:.3f} CAGR={f['cagr']:.2%} MDD={f['max_drawdown']:.2%} | OOS Sharpe={o['sharpe']:.3f} CAGR={o['cagr']:.2%} MDD={o['max_drawdown']:.2%}"


def main() -> int:
    frames = {m: load_market_frame(f"data/taifex/index/{m}_rolladj.csv") for m in MARKETS}
    # 相關性診斷（用 TX 代表）
    tx = frames["TX"]; sig = raw_signal(tx); ret = tx.ret
    print("=== 訊號 vs 報酬 相關性（TX）===")
    print(f"corr(sig[t], ret[t])   當日(洩漏源) = {sig.corr(ret):.4f}")
    print(f"corr(sig[t], ret[t+1]) 隔日(預測力) = {sig.corr(ret.shift(-1)):.4f}")
    print(f"corr(sig[t], ret[t+2]) 兩日(預測力) = {sig.corr(ret.shift(-2)):.4f}")
    print()
    print("=== 三版本組合績效 ===")
    for name, k in [("correct(shift+1)", 1), ("leaked(不shift,原bug)", 0), ("oracle(shift-1,未來1日)", -1)]:
        pos = {m: build_positions(frames[m], k) for m in MARKETS}
        rets = {m: frames[m].ret for m in MARKETS}
        net = portfolio_returns(pos, rets, 0.10, 2.0)
        print(f"{name:24s} {report(net)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
