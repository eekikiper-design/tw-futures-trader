#!/usr/bin/env python3
"""2007–2015 壓力測試：TX/TF/MTX trend ensemble（僅測試，不改現有策略）。"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from tw_futures.research.trend import ensemble_position, load_market_frame, performance, portfolio_returns

MARKETS = ["TX", "TF", "MTX"]
DIR = "data/taifex/history_index"


def main() -> int:
    pos, ret = {}, {}
    for c in MARKETS:
        df = load_market_frame(Path(DIR) / f"{c}_rolladj.csv")
        pos[c] = ensemble_position(df, 0.15)
        ret[c] = df.ret
    net = portfolio_returns(pos, ret, 0.10, 2.0)
    print("FULL", {k: round(v, 4) for k, v in performance(net).items()})
    yearly = (net.groupby(net.index.year).apply(lambda x: float((1 + x).prod() - 1))).round(4)
    print("yearly:")
    print(yearly.to_string())
    # crisis drawdown 2007-09 ~ 2009-12
    for start, end in [("2007-01-01", "2007-12-31"), ("2008-01-01", "2008-12-31"), ("2009-01-01", "2009-12-31")]:
        r = net.loc[start:end]
        m = performance(r)
        print(start[:4], {k: round(v, 4) for k, v in m.items()})
    out = Path("reports/crisis_stress"); out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([{"year": k, "return": v} for k, v in yearly.items()]).to_csv(out / "yearly.csv", index=False, encoding="utf-8")
    net.to_csv(out / "returns.csv", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
