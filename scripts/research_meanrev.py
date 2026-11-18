#!/usr/bin/env python3
"""指數均值回歸：TX 單市場，比較 trend。"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, "scripts")
from tw_futures.research.meanrev import meanrev_position
from tw_futures.research.trend import ensemble_position, load_market_frame, performance, portfolio_returns


def split(net):
    out = {}
    for label, sl in [("full", slice(None, None)), ("is", slice(None, "2021-12-31")), ("oos", slice("2022-01-01", None))]:
        r = net.loc[sl].dropna(); out.update({f"{label}_{k}": round(v, 4) for k, v in performance(r).items()})
    return out


def main() -> int:
    df = load_market_frame("data/taifex/index/TX_rolladj.csv")
    trend = ensemble_position(df, 0.15)
    mr = meanrev_position(df)
    for name, pos in [("trend_TX", trend), ("meanrev_TX", mr)]:
        net = portfolio_returns({"TX": pos}, {"TX": df.ret}, 0.10, 2.0)
        print(name, split(net))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
