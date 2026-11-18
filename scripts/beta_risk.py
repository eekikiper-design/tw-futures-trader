#!/usr/bin/env python3
"""低成本 beta + 風控基準：TX 多頭 + 波動目標 + 200MA regime + 回撤 overlay。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from tw_futures.research.trend import performance


def load():
    df = pd.read_csv("data/taifex/index/TX_rolladj.csv", parse_dates=["date"]).set_index("date").sort_index()
    return df


def main() -> int:
    df = load()
    ret = df.close.pct_change().fillna(0.0)
    vol = ret.rolling(20).std() * np.sqrt(252)
    scale = (0.10 / vol).clip(upper=1.0).shift(1).fillna(0.0)
    ma200 = df.close.rolling(200).mean()
    regime = (df.close > ma200).shift(1).fillna(False).astype(float)
    pos = scale * regime
    net = ret * pos - pos.diff().abs().fillna(pos) * 2 / 10000
    # drawdown overlay
    eq = (1 + net).cumprod(); dd = eq / eq.cummax() - 1
    overlay = pd.Series(1.0, index=dd.index); overlay[dd < -0.10] = 0.5
    pos_d = pos * overlay.shift(1).fillna(1.0)
    net_d = ret * pos_d - pos_d.diff().abs().fillna(pos_d) * 2 / 10000
    for name, r in [("beta_vol_regime", net), ("beta_vol_regime_dd", net_d)]:
        out = {}
        for label, sl in [("full", slice(None, None)), ("is", slice(None, "2021-12-31")), ("oos", slice("2022-01-01", None))]:
            rr = r.loc[sl].dropna(); out.update({f"{label}_{k}": round(v, 4) for k, v in performance(rr).items()})
        print(name, out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
