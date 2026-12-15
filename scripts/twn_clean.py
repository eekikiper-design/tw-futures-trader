#!/usr/bin/env python3
"""TWN 1 分 K 假 tick 清潔。

近月合約流動性枯竭時，TWN 會在單一分鐘內「自己跳」很大一段（假 tick），
但台指期 TXF 沒同步。這種假 tick 會餵給價差策略假訊號，必須補平。

規則：TWN 1 分跳動 > thr_twn（預設 0.3%）且 TXF 同 bar 跳動 < thr_txf（0.05%）
      → 視為假 tick，用前一根 TWN 價格補平。

回傳 (清潔後 TWN, 清掉的假 tick 根數)。
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def clean_fake_ticks(twn: pd.Series, txf: pd.Series,
                     thr_twn: float = 0.003, thr_txf: float = 0.0005) -> tuple[pd.Series, int]:
    both = pd.concat([txf.rename("txf"), twn.rename("twn")], axis=1, join="inner").dropna()
    fake = (both.twn.pct_change().abs() > thr_twn) & (both.txf.pct_change().abs() < thr_txf)
    n = int(fake.sum())
    if n == 0:
        return twn, 0
    both.loc[fake, "twn"] = np.nan
    both["twn"] = both.twn.ffill()
    out = twn.copy()
    out.loc[both.index] = both.twn
    return out, n


if __name__ == "__main__":
    import sys

    sys.path.insert(0, "scripts")
    twn = pd.concat([
        pd.read_csv("data/sgx/twn/twn_1min_ext.csv", parse_dates=["ts"]).set_index("ts")["close"],
        pd.read_csv("data/sgx/twn/twn_1min.csv", parse_dates=["ts"]).set_index("ts")["close"],
    ]).sort_index()
    txf = pd.concat([
        pd.read_csv("data/intraday/TXF_1min_ext.csv", parse_dates=["time"]).set_index("time")["close"],
        pd.read_csv("data/intraday/TXF_1min.csv", parse_dates=["time"]).set_index("time")["close"],
    ]).sort_index()
    _, n = clean_fake_ticks(twn[~twn.index.duplicated(keep="last")],
                            txf[~txf.index.duplicated(keep="last")])
    print(f"清掉假 tick：{n} 根")
