#!/usr/bin/env python3
"""Carry / roll-yield: standalone, blend, confirmation filter."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from tw_futures.research.carry import carry_position, load_term
from tw_futures.research.trend import TrendConfig, ensemble_position, load_market_frame, performance, portfolio_returns

MARKETS = ["TX", "TF", "XIF", "GTF"]


def data():
    trend, carry, ret = {}, {}, {}
    for c in MARKETS:
        df = load_market_frame(Path("data/taifex/index") / f"{c}_rolladj.csv")
        trend[c] = ensemble_position(df, 0.15)
        ret[c] = df.ret
        carry[c] = carry_position(load_term(c), df.ret, 0.15, 0.0)
    return pd.DataFrame(trend), pd.DataFrame(carry), pd.DataFrame(ret)


def split(net):
    out = {}
    for label, sl in [("full", slice(None, None)), ("is", slice(None, "2021-12-31")), ("oos", slice("2022-01-01", None))]:
        r = net.loc[sl].dropna(); out.update({f"{label}_{k}": v for k, v in performance(r).items()})
    return out


def main() -> int:
    T, C, R = data()
    rows = []
    rows.append({"strategy": "trend_baseline", **split(portfolio_returns(T.to_dict(), R.to_dict(), 0.10, 2))})
    for th in (0.0, 0.01, 0.02, 0.03):
        Cth = {c: carry_position(load_term(c), R[c], 0.15, th) for c in MARKETS}
        rows.append({"strategy": f"carry_{th:.2f}", **split(portfolio_returns(Cth, R.to_dict(), 0.10, 2))})
    blend = (T + C) / 2
    rows.append({"strategy": "trend_carry_50_50", **split(portfolio_returns(blend.to_dict(), R.to_dict(), 0.10, 2))})
    # carry filter: if carry conflicts with trend, halve
    agree = (T * C) >= 0
    filt = T * agree.replace(False, 0.5)
    rows.append({"strategy": "trend_carry_filter", **split(portfolio_returns(filt.to_dict(), R.to_dict(), 0.10, 2))})
    frame = pd.DataFrame(rows)
    out = Path("reports/agent_research/2026-11-17_carry"); out.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out / "metrics.csv", index=False, encoding="utf-8")
    print(frame[["strategy", "full_cagr", "full_sharpe", "full_max_drawdown", "is_sharpe", "oos_cagr", "oos_sharpe", "oos_max_drawdown"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
