#!/usr/bin/env python3
"""正價差「尖峰均值回歸」研究：basis > 門檻後，5/10/15 日內是否回落。

日線初步（phantom），tick 精確版待 Shioaji。
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


def load_basis() -> pd.DataFrame:
    front = pd.read_csv("data/taifex/front/front_month.csv", parse_dates=["date", "expiry"], dtype={"symbol": str})
    spot = {}
    for p in Path("data/asof/prices_2015_2026").glob("*.csv"):
        d = pd.read_csv(p, usecols=["date", "close"], parse_dates=["date"])
        spot[p.stem] = d.set_index("date")["close"]
    spot = pd.DataFrame(spot).sort_index()
    rows = []
    for sym, g in front.groupby("symbol"):
        if sym not in spot.columns:
            continue
        s = spot[sym].reindex(g.date).ffill()
        g = g.assign(spot=s.values).dropna(subset=["spot"])
        g["basis"] = (g.front_close - g.spot) / g.spot
        g["symbol"] = sym
        rows.append(g[["symbol", "date", "expiry", "basis"]])
    return pd.concat(rows)


def main(threshold: float = 0.006) -> int:
    allf = load_basis()
    fwd = {5: [], 10: [], 15: []}
    r0_5, r0_10, rhalf_10 = [], [], []
    for (sym, exp), g in allf.groupby(["symbol", "expiry"]):
        g = g.sort_values("date")
        b = g.basis.values; n = len(b)
        for i in range(n):
            if b[i] <= threshold:
                continue
            for k, lst in fwd.items():
                if i + k < n:
                    lst.append(b[i + k] - b[i])
            if i + 5 < n:
                r0_5.append(b[i + 5] <= 0)
            if i + 10 < n:
                r0_10.append(b[i + 10] <= 0)
                rhalf_10.append(b[i + 10] <= 0.003)
    print(f"basis > {threshold:.1%} 尖峰事件：{len(fwd[10])}")
    for k, lst in fwd.items():
        a = np.array(lst)
        print(f"  {k} 日後：mean {a.mean():+.3%} median {np.median(a):+.3%} 下降佔比 {np.mean(a < 0):.1%}")
    print(f"  10 日內回歸 ≤0：{np.mean(r0_10):.1%}；≤+0.3%（腰斬）：{np.mean(rhalf_10):.1%}；5 日內 ≤0：{np.mean(r0_5):.1%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
