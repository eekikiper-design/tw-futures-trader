#!/usr/bin/env python3
"""VCP 型態篩選研究（日線近似，無前視）：
找符合「趨勢 + 收縮 + 縮量 + 突破」的標的，量測後續 N 日漲幅與命中率。
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

STOCK_DIR = Path("data/asof/prices_2015_2026")


def load() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    close, high, low, vol = {}, {}, {}, {}
    for p in STOCK_DIR.glob("*.csv"):
        df = pd.read_csv(p, usecols=["date", "open", "high", "low", "close", "volume"], parse_dates=["date"]).dropna(subset=["close", "high", "low"])
        if df.empty:
            continue
        s = p.stem; x = df.set_index("date")
        close[s] = x["close"]; high[s] = x["high"]; low[s] = x["low"]; vol[s] = x["volume"]
    return pd.DataFrame(close).sort_index(), pd.DataFrame(high).sort_index(), pd.DataFrame(low).sort_index(), pd.DataFrame(vol).sort_index()


def setup_matrix(close, high, low, vol, thr=0.10, vol_ratio=0.8, brk=10) -> pd.DataFrame:
    ma50 = close.rolling(50).mean(); ma150 = close.rolling(150).mean(); ma200 = close.rolling(200).mean()
    trend = (close > ma150) & (close > ma200) & (ma150 > ma200) & (ma200 > ma200.shift(20)) & (ma50 > ma150)
    r10 = (high.rolling(10).max() - low.rolling(10).min()) / low.rolling(10).min()
    r20 = (high.rolling(20).max() - low.rolling(20).min()) / low.rolling(20).min()
    r60 = (high.rolling(60).max() - low.rolling(60).min()) / low.rolling(60).min()
    contraction = (r60 > r20) & (r20 > r10) & (r10 < thr)
    v20 = vol.rolling(20).mean(); v_prev = vol.shift(1)
    pivot = high.rolling(brk).max().shift(1)
    breakout = (close > pivot) & (vol > v_prev) & (vol > v20 * vol_ratio)
    return trend & contraction & breakout


def forward_returns(close, horizon: int) -> pd.DataFrame:
    return close.shift(-horizon) / close - 1


def main() -> int:
    close, high, low, vol = load()
    base = setup_matrix(close, high, low, vol)
    for N in (5, 10, 20):
        fwd = forward_returns(close, N)
        setup_ret = fwd[base].values.ravel()
        setup_ret = setup_ret[np.isfinite(setup_ret)]
        all_ret = fwd.values.ravel(); all_ret = all_ret[np.isfinite(all_ret)]
        print(f"N={N}: setups={int(base.sum().sum())} | hit(>0)={np.mean(setup_ret>0):.3f} mean={np.mean(setup_ret):.4f} | hit(+5%)={np.mean(setup_ret>0.05):.3f} | all hit(>0)={np.mean(all_ret>0):.3f} all mean={np.mean(all_ret):.4f}")
    print("--- parameter sweep (N=10) ---")
    fwd10 = forward_returns(close, 10)
    for thr in (0.08, 0.10, 0.12):
        for vr in (0.6, 0.8, 1.0):
            m = setup_matrix(close, high, low, vol, thr=thr, vol_ratio=vr)
            r = fwd10[m].values.ravel(); r = r[np.isfinite(r)]
            if len(r) == 0:
                continue
            print(f"thr={thr} vr={vr}: setups={int(m.sum().sum())} hit(>0)={np.mean(r>0):.3f} mean={np.mean(r):.4f} hit(+5%)={np.mean(r>0.05):.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
