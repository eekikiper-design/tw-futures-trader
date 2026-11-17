#!/usr/bin/env python3
"""CVaR tail-risk overlay on multi-market trend ensemble."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from tw_futures.research.cvar import cvar_scale, historical_cvar, tail_stats
from tw_futures.research.trend import TrendConfig, ensemble_position, load_market_frame, performance, portfolio_returns

MARKETS = ["TX", "TF", "XIF", "GTF"]


def base():
    pos, ret = {}, {}
    for c in MARKETS:
        df = load_market_frame(Path("data/taifex/index") / f"{c}_rolladj.csv")
        pos[c] = ensemble_position(df, 0.15)
        ret[c] = df.ret
    P, R = pd.DataFrame(pos), pd.DataFrame(ret)
    raw = sum(P[c].fillna(0) * R[c].fillna(0) for c in MARKETS) / len(MARKETS)
    vol = raw.rolling(20).std() * (252 ** 0.5)
    vscale = (0.10 / vol).clip(upper=1.0).shift(1).fillna(0.0)
    gross = (sum(P[c].fillna(0) for c in MARKETS) / len(MARKETS) * vscale).clip(-1.0, 1.0)
    turn = gross.diff().abs().fillna(gross.abs())
    net = raw * vscale - turn * 2 / 10000
    return raw, vscale, gross, net, P, R


def overlay(raw, vscale, gross, target_cvar, window):
    cscale = cvar_scale(raw * vscale, target_cvar, window)
    gross2 = (gross * cscale).clip(-1.0, 1.0)
    turn = gross2.diff().abs().fillna(gross2.abs())
    return raw * vscale * cscale - turn * 2 / 10000


def split(net):
    out = {}
    for label, sl in [("full", slice(None, None)), ("is", slice(None, "2021-12-31")), ("oos", slice("2022-01-01", None))]:
        r = net.loc[sl].dropna(); out.update({f"{label}_{k}": v for k, v in performance(r).items()}); out.update({f"{label}_{k}": v for k, v in tail_stats(r).items()})
    return out


def main() -> int:
    raw, vscale, gross, net, P, R = base()
    rows = [{"strategy": "baseline", **split(net)}]
    for window in (60, 120):
        for target in (0.010, 0.015, 0.020):
            rows.append({"strategy": f"cvar_{window}_{target:.3f}", "window": window, "target_cvar": target, **split(overlay(raw, vscale, gross, target, window))})
    frame = pd.DataFrame(rows)
    out = Path("reports/agent_research/2026-11-17_cvar"); out.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out / "metrics.csv", index=False, encoding="utf-8")
    print(frame[["strategy", "full_cagr", "full_sharpe", "full_max_drawdown", "full_cvar", "is_sharpe", "oos_cagr", "oos_sharpe", "oos_max_drawdown", "oos_cvar"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
