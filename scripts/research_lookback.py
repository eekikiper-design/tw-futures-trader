#!/usr/bin/env python3
"""B1/B2 lookback neighborhood test on multi-market portfolio."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from trend_ensemble import donchian, load_mtx, ma, metrics, tsmom

MARKETS = ["TX", "TF", "XIF", "GTF"]


def market_signal(code: str, ma_slow: int = 60, t63: int = 63, t126: int = 126) -> tuple[pd.Series, pd.Series]:
    df = load_mtx(f"data/taifex/index/{code}_rolladj.csv")
    comp = {"dc": donchian(df, 55, 20), "t63": tsmom(df, t63), "t126": tsmom(df, t126), "ma": ma(df, 20, ma_slow)}
    sig = sum(comp.values()) / len(comp)
    vol = df.ret.rolling(20).std() * np.sqrt(252)
    scale = (0.15 / vol).clip(upper=1.0).shift(1).fillna(0.0)
    return (sig * scale).clip(-1, 1), df.ret


def portfolio(ma_slow: int = 60, t63: int = 63, t126: int = 126) -> pd.Series:
    pos, ret = {}, {}
    for code in MARKETS:
        pos[code], ret[code] = market_signal(code, ma_slow, t63, t126)
    P = pd.DataFrame(pos); R = pd.DataFrame(ret)
    raw = sum(P[c].fillna(0) * R[c].fillna(0) for c in MARKETS) / len(MARKETS)
    vol = raw.rolling(20).std() * np.sqrt(252)
    scale = (0.10 / vol).clip(upper=1.0).shift(1).fillna(0.0)
    gross = (sum(P[c].fillna(0) for c in MARKETS) / len(MARKETS) * scale).clip(-1, 1)
    turnover = gross.diff().abs().fillna(gross.abs())
    return raw * scale - turnover * 2 / 10000


def split_metrics(net: pd.Series) -> dict:
    out = {}
    for label, sl in [("full", slice(None, None)), ("is", slice(None, "2021-12-31")), ("oos", slice("2022-01-01", None))]:
        r = net.loc[sl].dropna()
        out.update({f"{label}_{k}": v for k, v in metrics(r).items()})
    return out


def main() -> int:
    rows = []
    for v in (60, 80, 100, 120):
        rows.append({"axis": "B1_ma_slow", "value": v, **split_metrics(portfolio(ma_slow=v))})
    for v in (42, 63, 84):
        rows.append({"axis": "B2_tsmom63", "value": v, **split_metrics(portfolio(t63=v))})
    for v in (105, 126, 147):
        rows.append({"axis": "B2_tsmom126", "value": v, **split_metrics(portfolio(t126=v))})
    frame = pd.DataFrame(rows)
    out = Path("reports/agent_research/2026-11-16_B1_B2"); out.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out / "metrics.csv", index=False, encoding="utf-8")
    print(frame[["axis", "value", "full_cagr", "full_sharpe", "full_max_drawdown", "is_sharpe", "oos_cagr", "oos_sharpe", "oos_max_drawdown"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
