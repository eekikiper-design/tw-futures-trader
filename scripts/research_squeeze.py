#!/usr/bin/env python3
"""波動壓縮突破：單市場 TX 與多市場 portfolio，比較 baseline trend。"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, "scripts")
from tw_futures.research.squeeze import squeeze_position
from tw_futures.research.trend import ensemble_position, load_market_frame, performance, portfolio_returns

MARKETS = ["TX", "TF", "XIF", "GTF"]


def load(code):
    return load_market_frame(f"data/taifex/index/{code}_rolladj.csv")


def split(net):
    out = {}
    for label, sl in [("full", slice(None, None)), ("is", slice(None, "2021-12-31")), ("oos", slice("2022-01-01", None))]:
        r = net.loc[sl].dropna(); out.update({f"{label}_{k}": round(v, 4) for k, v in performance(r).items()})
    return out


def main() -> int:
    # single TX
    tx = load("TX")
    trend_tx = ensemble_position(tx, 0.15)
    sq_tx = squeeze_position(tx)
    for name, pos in [("trend_TX", trend_tx), ("squeeze_TX", sq_tx)]:
        net = portfolio_returns({"TX": pos}, {"TX": tx.ret}, 0.10, 2.0)
        print(name, split(net))
    # multi-market
    tp, sp, rp = {}, {}, {}
    for c in MARKETS:
        df = load(c)
        tp[c] = ensemble_position(df, 0.15)
        sp[c] = squeeze_position(df)
        rp[c] = df.ret
    for name, P in [("trend_4", tp), ("squeeze_4", sp)]:
        net = portfolio_returns(P, rp, 0.10, 2.0)
        print(name, split(net))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
