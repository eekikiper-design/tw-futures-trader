#!/usr/bin/env python3
"""找配對 v2：同產業 + 正相關 + 流動性過濾 + 價差均值回歸。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


def load_futures(min_vol: float = 50.0) -> pd.DataFrame:
    frames, _vols = {}, {}
    for p in Path("data/taifex/continuous").glob("*.csv"):
        df = pd.read_csv(p, usecols=["date", "adj_close", "volume"], parse_dates=["date"]).dropna(subset=["adj_close"])
        if not df.empty:
            s = p.stem
            if df["volume"].mean() >= min_vol:
                frames[s] = df.set_index("date")["adj_close"]
    return pd.DataFrame(frames).sort_index()


def ar1_half_life(spread: np.ndarray) -> tuple:
    y = spread[1:]; x = spread[:-1]
    if len(y) < 100 or x.std() == 0:
        return np.nan, np.nan
    beta = np.cov(y, x)[0, 1] / np.var(x)
    hl = -np.log(2) / np.log(beta) if 0 < beta < 1 else np.nan
    return beta, hl


def main() -> int:
    universe = pd.read_csv("data/asof/universe.csv", dtype={"symbol": str})
    sec = dict(zip(universe.symbol, universe.sector))
    px = load_futures(min_vol=50)
    S = [s for s in px.columns if s in sec]
    px = px[S]
    logpx = np.log(px)
    ret = logpx.diff()
    is_mask = (px.index >= "2015-01-01") & (px.index <= "2021-12-31")
    corr = ret[is_mask].corr().values
    n = len(S)
    rows = []
    for i in range(n):
        for j in range(i + 1, n):
            c = corr[i, j]
            if not np.isfinite(c) or sec[S[i]] != sec[S[j]] or c < 0.55:  # 同產業 + 高正相關
                continue
            la = logpx[S[i]].dropna(); lb = logpx[S[j]].dropna()
            idx = la.index.intersection(lb.index)
            la = la.loc[idx].values; lb = lb.loc[idx].values
            if len(la) < 300:
                continue
            X = np.column_stack([np.ones(len(lb)), lb])
            coef, *_ = np.linalg.lstsq(X, la, rcond=None)
            spread = la - coef[0] - coef[1] * lb
            ar1, hl = ar1_half_life(spread)
            if np.isfinite(hl) and 1 <= hl <= 25 and ar1 < 0.95:
                rows.append({"A": S[i], "B": S[j], "sector": sec[S[i]], "corr": round(c, 3),
                             "beta": round(coef[1], 3), "ar1": round(ar1, 3), "half_life": round(hl, 1)})
    out = pd.DataFrame(rows).sort_values(["sector", "half_life"])
    print(f"同產業 + 正相關 + 強回歸配對：{len(out)}")
    print("\n各產業 Top 配對（半衰期最短）:")
    for sector, g in out.groupby("sector"):
        print(f"\n[{sector}]")
        print(g.head(3).to_string(index=False))
    out.to_csv("data/taifex/pairs_candidates.csv", index=False, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
