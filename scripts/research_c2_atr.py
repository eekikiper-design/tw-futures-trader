#!/usr/bin/env python3
"""C2: ATR20 stop overlay on multi-market trend ensemble."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from multi_market_portfolio import MARKETS, market_position
from trend_ensemble import metrics


def atr(df: pd.DataFrame, window: int = 20) -> pd.Series:
    prev = df.close.shift(1)
    tr = pd.concat([df.high - df.low, (df.high - prev).abs(), (df.low - prev).abs()], axis=1).max(axis=1)
    return tr.rolling(window, min_periods=window).mean()


def stopped_position(code: str, pos: pd.Series, k: float, cooldown: int = 5) -> pd.Series:
    df = pd.read_csv(f"data/taifex/index/{code}_rolladj.csv", parse_dates=["date"]).set_index("date").sort_index()
    a = atr(df).shift(1).reindex(pos.index).ffill()
    close = df.close.reindex(pos.index).ffill()
    out = pd.Series(0.0, index=pos.index)
    current = 0.0; entry = np.nan; stop = np.nan; cooldown_until = -1
    for i, day in enumerate(pos.index):
        target = float(pos.loc[day]) if pd.notna(pos.loc[day]) else 0.0
        px = float(close.loc[day]) if pd.notna(close.loc[day]) else np.nan
        av = float(a.loc[day]) if pd.notna(a.loc[day]) else np.nan
        if i < cooldown_until:
            out.loc[day] = 0.0; current = 0.0; continue
        if current != 0 and np.isfinite(stop) and np.isfinite(px):
            hit = (current > 0 and px <= stop) or (current < 0 and px >= stop)
            if hit:
                out.loc[day] = 0.0; current = 0.0; cooldown_until = i + cooldown; continue
        if target == 0:
            out.loc[day] = 0.0; current = 0.0; stop = np.nan; continue
        if current == 0 or np.sign(target) != np.sign(current):
            current = float(np.sign(target)); entry = px
            stop = entry - current * k * av if np.isfinite(av) else np.nan
        # keep same sign; update trailing? C2 is fixed entry-ATR stop, no trailing
        out.loc[day] = current
    return out


def portfolio(k: float) -> pd.Series:
    pos, ret = {}, {}
    for c in MARKETS:
        raw_pos, r = market_position(c, 0.15)
        pos[c] = raw_pos if k == 0 else stopped_position(c, raw_pos, k)
        ret[c] = r
    P = pd.DataFrame(pos); R = pd.DataFrame(ret)
    raw = sum(P[c].fillna(0) * R[c].fillna(0) for c in MARKETS) / len(MARKETS)
    vol = raw.rolling(20).std() * np.sqrt(252)
    scale = (0.10 / vol).clip(upper=1.0).shift(1).fillna(0.0)
    gross = (sum(P[c].fillna(0) for c in MARKETS) / len(MARKETS) * scale).clip(-1, 1)
    turnover = gross.diff().abs().fillna(gross.abs())
    return raw * scale - turnover * 2 / 10000


def split(net):
    out = {}
    for label, sl in [("full", slice(None, None)), ("is", slice(None, "2021-12-31")), ("oos", slice("2022-01-01", None))]:
        r = net.loc[sl].dropna(); out.update({f"{label}_{k}": v for k, v in metrics(r).items()})
    return out


def main() -> int:
    rows = []
    for k in (0, 2, 3, 4):
        rows.append({"atr_k": k, **split(portfolio(k))})
    frame = pd.DataFrame(rows)
    out = Path("reports/agent_research/2026-11-16_C2"); out.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out / "metrics.csv", index=False, encoding="utf-8")
    print(frame[["atr_k", "full_cagr", "full_sharpe", "full_max_drawdown", "is_sharpe", "oos_cagr", "oos_sharpe", "oos_max_drawdown"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
