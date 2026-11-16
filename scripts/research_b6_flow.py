#!/usr/bin/env python3
"""B6: spot turnover/breadth/institutional flow confirmation filter."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from multi_market_portfolio import MARKETS, market_position
from trend_ensemble import metrics


def build_spot() -> pd.DataFrame:
    frames = []
    for p in sorted(Path("data/asof/prices_2015_2026").glob("*.csv")):
        try:
            df = pd.read_csv(p, usecols=["date", "close", "volume"])
        except Exception:
            continue
        if df.empty:
            continue
        df["date"] = pd.to_datetime(df["date"])
        df["symbol"] = p.stem
        frames.append(df)
    long = pd.concat(frames, ignore_index=True)
    close = long.pivot(index="date", columns="symbol", values="close").sort_index()
    volume = long.pivot(index="date", columns="symbol", values="volume").sort_index()
    turnover = (close * volume).sum(axis=1)
    breadth = (close > close.rolling(20).mean()).mean(axis=1)
    flows = []
    for f in ("data/finmind_2015_2022/sector_flows.csv", "data/finmind/sector_flows.csv"):
        d = pd.read_csv(f, usecols=["date", "net_value"])
        d["date"] = pd.to_datetime(d["date"])
        flows.append(d.groupby("date")["net_value"].sum())
    flow = pd.concat(flows).groupby(level=0).sum().sort_index().reindex(close.index).ffill()
    turn_z = (turnover / turnover.rolling(20).mean() - 1) / (turnover / turnover.rolling(20).mean()).rolling(20).std()
    flow_z = (flow - flow.rolling(20).mean()) / flow.rolling(20).std()
    score = 0.4 * np.tanh(turn_z) + 0.3 * (2 * breadth - 1) + 0.3 * np.tanh(flow_z)
    return pd.DataFrame({"turnover": turnover, "breadth": breadth, "flow": flow, "score": score}).dropna()


def portfolio(filter_mode: str, threshold: float) -> pd.Series:
    pos, ret = {}, {}
    for c in MARKETS:
        pos[c], ret[c] = market_position(c, 0.15)
    P = pd.DataFrame(pos); R = pd.DataFrame(ret)
    spot = build_spot()["score"].reindex(P.index).ffill().shift(1)
    raw = sum(P[c].fillna(0) * R[c].fillna(0) for c in MARKETS) / len(MARKETS)
    gross = sum(P[c].fillna(0) for c in MARKETS) / len(MARKETS)
    if filter_mode != "none":
        aligned = np.sign(gross) * spot > threshold
        factor = pd.Series(1.0, index=P.index)
        if filter_mode == "binary":
            factor[~aligned] = 0.0
        else:
            factor[~aligned] = 0.5
        raw = raw * factor
        gross = gross * factor
    vol = raw.rolling(20).std() * np.sqrt(252)
    scale = (0.10 / vol).clip(upper=1.0).shift(1).fillna(0.0)
    gross = (gross * scale).clip(-1, 1)
    turnover = gross.diff().abs().fillna(gross.abs())
    return raw * scale - turnover * 2 / 10000


def split(net):
    out = {}
    for label, sl in [("full", slice(None, None)), ("is", slice(None, "2021-12-31")), ("oos", slice("2022-01-01", None))]:
        r = net.loc[sl].dropna(); out.update({f"{label}_{k}": v for k, v in metrics(r).items()})
    return out


def main() -> int:
    rows = []
    for mode, threshold in [("none", 0.0), ("binary", 0.0), ("half", 0.0), ("binary", 0.2), ("half", 0.2)]:
        rows.append({"filter": mode, "threshold": threshold, **split(portfolio(mode, threshold))})
    frame = pd.DataFrame(rows)
    out = Path("reports/agent_research/2026-11-16_B6"); out.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out / "metrics.csv", index=False, encoding="utf-8")
    print(frame[["filter", "threshold", "full_cagr", "full_sharpe", "full_max_drawdown", "is_sharpe", "oos_cagr", "oos_sharpe", "oos_max_drawdown"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
