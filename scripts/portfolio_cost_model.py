#!/usr/bin/env python3
"""多市場 portfolio 使用各市場實際成本 bps 重跑。"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import yaml

from multi_market_portfolio import MARKETS, market_position

CONFIG = yaml.safe_load(Path("config/portfolio.yaml").read_text(encoding="utf-8"))


def metrics(r):
    r = r.dropna()
    eq = (1 + r).cumprod(); years = len(r) / 252; dd = eq / eq.cummax() - 1
    return {"total_return": float(eq.iloc[-1] - 1), "cagr": float(eq.iloc[-1] ** (1 / years) - 1), "sharpe": float(r.mean() / r.std(ddof=1) * (252 ** 0.5)), "max_drawdown": float(dd.min())}


def main() -> int:
    positions = {}; returns = {}
    for code in MARKETS:
        pos, ret = market_position(code, 0.15)
        positions[code] = pos; returns[code] = ret
    costs = pd.read_csv("reports/cost_model/costs.csv").set_index("market")["cost_bps_per_side"].to_dict()
    pos = pd.DataFrame(positions); ret = pd.DataFrame(returns)
    rows = []
    for target in (0.10, 0.12, 0.15):
        gross = sum(pos[c].fillna(0) for c in MARKETS) / len(MARKETS)
        raw = sum(pos[c].fillna(0) * ret[c].fillna(0) for c in MARKETS) / len(MARKETS)
        cost = sum(pos[c].diff().abs().fillna(pos[c].abs()) * costs.get(c, 2.0) / 10000 for c in MARKETS) / len(MARKETS)
        net_market = raw - cost
        vol = net_market.rolling(20).std() * (252 ** 0.5)
        scale = (target / vol).clip(upper=1.0).shift(1).fillna(0.0)
        gross2 = (gross * scale).clip(-1, 1)
        turnover = gross2.diff().abs().fillna(gross2.abs())
        net = net_market * scale - turnover * 2 / 10000
        rows.append({"target": target, **metrics(net), "avg_gross": float(gross2.abs().mean())})
    frame = pd.DataFrame(rows); out = Path("reports/portfolio_cost_model"); out.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out / "metrics.csv", index=False, encoding="utf-8")
    print(frame.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
