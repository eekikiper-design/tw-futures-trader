#!/usr/bin/env python3
"""D1: Donchian exit 20 -> 10/30/40 on multi-market portfolio."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from trend_ensemble import donchian, load_mtx, ma, metrics, tsmom

MARKETS = ["TX", "TF", "XIF", "GTF"]


def market_pos(code: str, exit_n: int) -> tuple[pd.Series, pd.Series]:
    df = load_mtx(f"data/taifex/index/{code}_rolladj.csv")
    comp = {"dc": donchian(df, 55, exit_n), "t63": tsmom(df, 63), "t126": tsmom(df, 126), "ma": ma(df, 20, 60)}
    sig = sum(comp.values()) / len(comp)
    vol = df.ret.rolling(20).std() * np.sqrt(252)
    scale = (0.15 / vol).clip(upper=1.0).shift(1).fillna(0.0)
    return (sig * scale).clip(-1, 1), df.ret


def portfolio(exit_n: int, cost_bps: float = 2.0) -> pd.Series:
    pos, ret = {}, {}
    for c in MARKETS:
        pos[c], ret[c] = market_pos(c, exit_n)
    P = pd.DataFrame(pos); R = pd.DataFrame(ret)
    raw = sum(P[c].fillna(0) * R[c].fillna(0) for c in MARKETS) / len(MARKETS)
    vol = raw.rolling(20).std() * np.sqrt(252)
    scale = (0.10 / vol).clip(upper=1.0).shift(1).fillna(0.0)
    gross = (sum(P[c].fillna(0) for c in MARKETS) / len(MARKETS) * scale).clip(-1, 1)
    turnover = gross.diff().abs().fillna(gross.abs())
    return raw * scale - turnover * cost_bps / 10000


def split(net):
    out = {}
    for label, sl in [("full", slice(None, None)), ("is", slice(None, "2021-12-31")), ("oos", slice("2022-01-01", None))]:
        r = net.loc[sl].dropna(); out.update({f"{label}_{k}": v for k, v in metrics(r).items()})
    return out


def main() -> int:
    rows = []
    for n in (10, 20, 30, 40):
        rows.append({"exit": n, **split(portfolio(n))})
    frame = pd.DataFrame(rows)
    out = Path("reports/agent_research/2026-11-16_D1"); out.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out / "metrics.csv", index=False, encoding="utf-8")
    print(frame[["exit", "full_cagr", "full_sharpe", "full_max_drawdown", "is_sharpe", "oos_cagr", "oos_sharpe", "oos_max_drawdown"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
