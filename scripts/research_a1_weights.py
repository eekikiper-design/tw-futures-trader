#!/usr/bin/env python3
"""A1: equal weight vs inverse-vol / risk parity (60d) on multi-market portfolio."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from trend_ensemble import donchian, load_mtx, ma, metrics, tsmom

MARKETS = ["TX", "TF", "XIF", "GTF"]


def market_pos(code: str) -> tuple[pd.Series, pd.Series]:
    df = load_mtx(f"data/taifex/index/{code}_rolladj.csv")
    comp = {"dc": donchian(df, 55, 20), "t63": tsmom(df, 63), "t126": tsmom(df, 126), "ma": ma(df, 20, 60)}
    sig = sum(comp.values()) / len(comp)
    vol = df.ret.rolling(20).std() * np.sqrt(252)
    scale = (0.15 / vol).clip(upper=1.0).shift(1).fillna(0.0)
    return (sig * scale).clip(-1, 1), df.ret


def weights(mode: str, positions: pd.DataFrame, rets: pd.DataFrame) -> pd.DataFrame:
    idx = positions.index
    if mode == "equal":
        return pd.DataFrame(1.0 / len(MARKETS), index=idx, columns=MARKETS)
    window = 20 if mode == "inverse_vol_20" else 60
    vol = rets.rolling(window, min_periods=max(10, window // 2)).std() * np.sqrt(252)
    inv = 1.0 / vol.replace(0, np.nan)
    w = inv.div(inv.sum(axis=1), axis=0).shift(1)
    return w.reindex(idx).fillna(1.0 / len(MARKETS))


def portfolio(mode: str, cost_bps: float = 2.0, markets: list[str] | None = None) -> pd.Series:
    markets = markets or MARKETS
    pos, ret = {}, {}
    for c in markets:
        pos[c], ret[c] = market_pos(c)
    P = pd.DataFrame(pos); R = pd.DataFrame(ret)
    W = weights(mode, P, R)
    raw = sum(W[c].fillna(0) * P[c].fillna(0) * R[c].fillna(0) for c in markets)
    gross = sum(W[c].fillna(0) * P[c].fillna(0) for c in markets)
    vol = raw.rolling(20).std() * np.sqrt(252)
    scale = (0.10 / vol).clip(upper=1.0).shift(1).fillna(0.0)
    gross = (gross * scale).clip(-1, 1)
    turnover = gross.diff().abs().fillna(gross.abs())
    return raw * scale - turnover * cost_bps / 10000


def split(net):
    out = {}
    for label, sl in [("full", slice(None, None)), ("is", slice(None, "2021-12-31")), ("oos", slice("2022-01-01", None))]:
        r = net.loc[sl].dropna(); out.update({f"{label}_{k}": v for k, v in metrics(r).items()})
    return out


def main() -> int:
    rows = []
    for mode in ("equal", "inverse_vol_20", "inverse_vol_60"):
        rows.append({"test": "base", "mode": mode, **split(portfolio(mode))})
    for cost in (5, 10):
        rows.append({"test": "cost", "mode": "inverse_vol_60", "cost_bps": cost, **split(portfolio("inverse_vol_60", cost_bps=cost))})
    for drop in MARKETS:
        rows.append({"test": "leave_one_out", "mode": "inverse_vol_60", "dropped": drop, **split(portfolio("inverse_vol_60", markets=[m for m in MARKETS if m != drop]))})
    frame = pd.DataFrame(rows)
    out = Path("reports/agent_research/2026-11-16_A1"); out.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out / "metrics.csv", index=False, encoding="utf-8")
    print(frame[["test", "mode", "cost_bps", "dropped", "full_cagr", "full_sharpe", "full_max_drawdown", "oos_cagr", "oos_sharpe", "oos_max_drawdown"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
