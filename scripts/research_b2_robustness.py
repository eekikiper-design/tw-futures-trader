#!/usr/bin/env python3
"""B2 TSMOM63=42 robustness：成本、leave-one-out、分年。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from trend_ensemble import donchian, load_mtx, ma, metrics, tsmom

MARKETS = ["TX", "TF", "XIF", "GTF"]


def market_pos(code: str, t63: int) -> tuple[pd.Series, pd.Series]:
    df = load_mtx(f"data/taifex/index/{code}_rolladj.csv")
    comp = {"dc": donchian(df, 55, 20), "t63": tsmom(df, t63), "t126": tsmom(df, 126), "ma": ma(df, 20, 60)}
    sig = sum(comp.values()) / len(comp)
    vol = df.ret.rolling(20).std() * np.sqrt(252)
    scale = (0.15 / vol).clip(upper=1.0).shift(1).fillna(0.0)
    return (sig * scale).clip(-1, 1), df.ret


def portfolio(t63: int, markets: list[str] | None = None, cost_bps: float = 2.0) -> pd.Series:
    markets = markets or MARKETS
    pos, ret = {}, {}
    for c in markets:
        pos[c], ret[c] = market_pos(c, t63)
    P = pd.DataFrame(pos); R = pd.DataFrame(ret)
    raw = sum(P[c].fillna(0) * R[c].fillna(0) for c in markets) / len(markets)
    vol = raw.rolling(20).std() * np.sqrt(252)
    scale = (0.10 / vol).clip(upper=1.0).shift(1).fillna(0.0)
    gross = (sum(P[c].fillna(0) for c in markets) / len(markets) * scale).clip(-1, 1)
    turnover = gross.diff().abs().fillna(gross.abs())
    return raw * scale - turnover * cost_bps / 10000


def split(net):
    out = {}
    for label, sl in [("full", slice(None, None)), ("is", slice(None, "2021-12-31")), ("oos", slice("2022-01-01", None))]:
        r = net.loc[sl].dropna(); out.update({f"{label}_{k}": v for k, v in metrics(r).items()})
    return out


def main() -> int:
    out = Path("reports/agent_research/2026-11-16_B2_robustness"); out.mkdir(parents=True, exist_ok=True)
    rows = []
    for t in (42, 63):
        for cost in (2, 5, 10):
            rows.append({"test": "cost", "t63": t, "cost_bps": cost, **split(portfolio(t, cost_bps=cost))})
    for drop in MARKETS:
        keep = [m for m in MARKETS if m != drop]
        rows.append({"test": "leave_one_out", "dropped": drop, "t63": 42, "cost_bps": 2, **split(portfolio(42, markets=keep))})
    frame = pd.DataFrame(rows); frame.to_csv(out / "metrics.csv", index=False, encoding="utf-8")
    net42 = portfolio(42)
    yearly = net42.loc["2022-01-01":].groupby(net42.loc["2022-01-01":].index.year).apply(lambda x: float((1 + x).prod() - 1))
    yearly.to_csv(out / "yearly_oos.csv", encoding="utf-8")
    print(frame[["test", "t63", "dropped", "cost_bps", "oos_cagr", "oos_sharpe", "oos_max_drawdown"]].to_string(index=False))
    print("\nYearly 42")
    print(yearly.to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
