#!/usr/bin/env python3
"""配對 z-score 回歸（修正版）：60 日滾動 beta（shift 1，無前視）。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


PAIRS = [("2881_fut", "2882_fut", "富邦金-國泰金"), ("1101_fut", "1102_fut", "台泥-亞泥"),
         ("2002_fut", "2006_fut", "中鋼-東鋼"), ("2317_fut", "2382_fut", "鴻海-廣達")]


def daily_close(name) -> pd.Series:
    p = Path(f"data/intraday/{name}_1min.csv")
    if not p.exists():
        return pd.Series(dtype=float)
    df = pd.read_csv(p, parse_dates=["time"])
    df["d"] = df.time.dt.date
    return df.groupby("d").close.last()


def rolling_beta(la: pd.Series, lb: pd.Series, window: int = 60) -> pd.Series:
    betas = np.full(len(la), np.nan)
    a = la.values; b = lb.values
    for i in range(window, len(la)):
        betas[i] = np.polyfit(b[i - window:i], a[i - window:i], 1)[0]
    return pd.Series(betas, index=la.index).shift(1)  # 用 t-1 的 beta


def perf(ret, label):
    r = ret.dropna()
    if len(r) == 0:
        print(f"{label}: 無交易"); return
    years = len(r) / 252
    sharpe = r.mean() / r.std(ddof=1) * np.sqrt(252) if r.std(ddof=1) > 0 else 0
    eq = (1 + r).cumprod(); mdd = (eq / eq.cummax() - 1).min()
    cagr = eq.iloc[-1] ** (1 / years) - 1 if years > 0 and eq.iloc[-1] > 0 else 0
    n = int((r != 0).sum())
    print(f"{label}: 交易{n}筆 年化={cagr:.1%} Sharpe={sharpe:.2f} MDD={mdd:.1%}")


def main() -> int:
    for fa, fb, name in PAIRS:
        a = daily_close(fa); b = daily_close(fb)
        if a.empty or b.empty:
            print(f"{name}: 缺資料"); continue
        idx = a.index.intersection(b.index)
        la = np.log(a.loc[idx]); lb = np.log(b.loc[idx])
        beta = rolling_beta(la, lb, 60)
        spread = la - beta * lb
        mean = spread.rolling(60).mean(); std = spread.rolling(60).std()
        z = (spread - mean) / std
        pos = pd.Series(0.0, index=idx)
        p = 0
        for i in range(1, len(idx)):
            zi = z.iloc[i - 1]
            if pd.isna(zi):
                continue
            if p == 0:
                if zi < -2: p = 1
                elif zi > 2: p = -1
            elif p == 1 and zi >= 0: p = 0
            elif p == -1 and zi <= 0: p = 0
            pos.iloc[i] = p
        ret = pos * spread.diff() - pos.diff().abs().fillna(0) * 0.0004
        perf(ret, name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
