#!/usr/bin/env python3
"""用同步 1 分K 重測原策略：basis 回歸 + 期現基差 + 配對 z-score。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


def load_1min(name) -> pd.DataFrame:
    p = Path(f"data/intraday/{name}_1min.csv")
    if not p.exists():
        return pd.DataFrame()
    df = pd.read_csv(p, parse_dates=["time"])
    return df


def daily_snapshot(df, hour=13, minute=20):
    m = df[(df.time.dt.hour == hour) & (df.time.dt.minute == minute)].copy()
    m["d"] = m.time.dt.date
    return m.groupby("d").close.last()


def sync_basis_series(symbol):
    spot = daily_snapshot(load_1min(f"{symbol}_spot"))
    fut = daily_snapshot(load_1min(f"{symbol}_fut"))
    if spot.empty or fut.empty:
        return pd.Series(dtype=float)
    idx = spot.index.intersection(fut.index)
    return (fut.loc[idx] - spot.loc[idx]) / spot.loc[idx]


def perf(ret, label):
    r = ret.dropna()
    if len(r) == 0:
        print(f"{label}: 無資料"); return
    years = len(r) / 252
    sharpe = r.mean() / r.std(ddof=1) * np.sqrt(252) if r.std(ddof=1) > 0 else 0
    eq = (1 + r).cumprod(); mdd = (eq / eq.cummax() - 1).min()
    cagr = eq.iloc[-1] ** (1 / years) - 1 if years > 0 else 0
    print(f"{label}: n={len(r)} 年化={cagr:.1%} Sharpe={sharpe:.2f} MDD={mdd:.1%}")


def basis_reversion(basis: pd.Series, entry=0.006, days=10, cost=0.004) -> pd.Series:
    b = basis.values; idx = basis.index; n = len(b)
    ret = np.zeros(n)
    i = 0
    while i < n:
        if b[i] <= entry:
            i += 1; continue
        exit_i = min(i + days, n - 1)
        # 10 日內若回歸到 0 就出場
        for j in range(i + 1, min(i + days, n)):
            if b[j] <= 0:
                exit_i = j; break
        ret[exit_i] = b[i] - b[exit_i] - cost
        i = exit_i + 1
    return pd.Series(ret, index=idx)


def main() -> int:
    symbols = ["2330", "2454", "2317", "2382", "2882", "2881", "1101", "2002"]
    print("=== 同步 basis 分布（13:20，2024~2026）===")
    all_basis = []
    for s in symbols:
        b = sync_basis_series(s)
        if not b.empty:
            all_basis.append(b)
    if all_basis:
        bb = pd.concat(all_basis)
        print(f"樣本 {len(bb)}，P50 {bb.median():.3%} P75 {bb.quantile(0.75):.3%} P90 {bb.quantile(0.9):.3%} P95 {bb.quantile(0.95):.3%}")
        print(f">0.6% 佔比 {np.mean(bb > 0.006):.2%}")

    print("\n=== basis 回歸（同步，進場 0.6%，10 日，含 0.4% 成本）===")
    rets = []
    for s in symbols:
        b = sync_basis_series(s)
        if not b.empty:
            r = basis_reversion(b)
            rets.append(r)
    if rets:
        combined = pd.concat(rets).sort_index()
        perf(combined, "合併")

    print("\n=== 配對 z-score（同步期貨 13:20）===")
    pairs = [("2881_fut", "2882_fut", "富邦金-國泰金"), ("1101_fut", "1102_fut", "台泥-亞泥"),
             ("2002_fut", "2006_fut", "中鋼-東鋼"), ("2317_fut", "2382_fut", "鴻海-廣達")]
    for fa, fb, name in pairs:
        a = daily_snapshot(load_1min(fa)); b = daily_snapshot(load_1min(fb))
        if a.empty or b.empty:
            print(f"{name}: 缺資料"); continue
        idx = a.index.intersection(b.index)
        la = np.log(a.loc[idx]); lb = np.log(b.loc[idx])
        beta = np.polyfit(lb.values, la.values, 1)[0]
        spread = la - beta * lb
        z = (spread - spread.rolling(60).mean()) / spread.rolling(60).std()
        # z-score 回歸（用 t-1）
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
