#!/usr/bin/env python3
"""配對交易 z-score 價差回歸回測（已知經濟配對）。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


def load_futures() -> pd.DataFrame:
    frames = {}
    for p in Path("data/taifex/continuous").glob("*.csv"):
        df = pd.read_csv(p, usecols=["date", "adj_close"], parse_dates=["date"]).dropna(subset=["adj_close"])
        if not df.empty:
            frames[p.stem] = df.set_index("date")["adj_close"]
    return pd.DataFrame(frames).sort_index()


KNOWN_PAIRS = [
    ("2881", "2882", "富邦金-國泰金"),
    ("1101", "1102", "台泥-亞泥"),
    ("2002", "2006", "中鋼-東鋼"),
    ("2317", "2382", "鴻海-廣達"),
    ("2884", "2891", "玉山金-中信金"),
]


def backtest(A: pd.Series, B: pd.Series, entry_z: float = 2.0, exit_z: float = 0.0, window: int = 60, cost: float = 0.0004) -> dict:
    la = np.log(A.replace(0, np.nan)); lb = np.log(B.replace(0, np.nan))
    idx = la.index.intersection(lb.index)
    la = la.loc[idx].replace([np.inf, -np.inf], np.nan)
    lb = lb.loc[idx].replace([np.inf, -np.inf], np.nan)
    valid = la.notna() & lb.notna()
    la = la[valid]; lb = lb[valid]
    idx = la.index
    # IS 固定 beta
    is_mask = idx <= "2021-12-31"
    beta = np.polyfit(lb[is_mask].values, la[is_mask].values, 1)[0]
    spread = (la - beta * lb)
    mean = spread.rolling(window).mean()
    std = spread.rolling(window).std()
    z = (spread - mean) / std
    pos = pd.Series(0.0, index=idx)
    p = 0
    for i in range(1, len(idx)):
        zi = z.iloc[i - 1]  # 用 t-1
        if pd.isna(zi):
            continue
        if p == 0:
            if zi < -entry_z: p = 1
            elif zi > entry_z: p = -1
        elif p == 1 and zi >= exit_z: p = 0
        elif p == -1 and zi <= exit_z: p = 0
        pos.iloc[i] = p
    dspread = spread.diff()
    ret = (pos * dspread) - pos.diff().abs().fillna(0) * cost
    return {"ret": ret, "z": z, "beta": beta}


def perf(ret, label):
    r = ret.dropna()
    if len(r) == 0:
        return
    years = len(r) / 252
    sharpe = r.mean() / r.std(ddof=1) * np.sqrt(252) if r.std(ddof=1) > 0 else 0
    eq = (1 + r).cumprod(); mdd = (eq / eq.cummax() - 1).min()
    cagr = eq.iloc[-1] ** (1 / years) - 1 if years > 0 else 0
    print(f"{label}: n={len(r)} 年化={cagr:.1%} Sharpe={sharpe:.2f} MDD={mdd:.1%}")


def main() -> int:
    px = load_futures()
    for a, b, name in KNOWN_PAIRS:
        if a not in px.columns or b not in px.columns:
            print(f"{name}: 缺資料"); continue
        r = backtest(px[a], px[b])
        print(f"\n=== {name}（{a} vs {b}）beta={r['beta']:.2f} ===")
        perf(r["ret"], "Full")
        perf(r["ret"].loc["2022-01-01":], "OOS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
