#!/usr/bin/env python3
"""Risk-off 放空 MTX 的先導評估（不是個股空單）。"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from tw_futures.intel.loader import load_daily_frame


def perf(returns: pd.Series) -> dict:
    returns = returns.dropna()
    eq = (1 + returns).cumprod()
    years = len(returns) / 252
    cagr = eq.iloc[-1] ** (1 / years) - 1 if years > 0 and eq.iloc[-1] > 0 else np.nan
    dd = eq / eq.cummax() - 1
    return {
        "total_return": float(eq.iloc[-1] - 1),
        "cagr": float(cagr),
        "sharpe": float(returns.mean() / returns.std(ddof=1) * np.sqrt(252)) if len(returns) > 1 and returns.std(ddof=1) > 0 else 0.0,
        "max_drawdown": float(dd.min()),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--daily", default="reports/sector_rotation/weekly_next_open/2023-01-03_2026-11-13_blended/daily.csv")
    parser.add_argument("--bars-dir", default="data/bars")
    parser.add_argument("--short-weight", type=float, default=0.5)
    parser.add_argument("--cost-bps", type=float, default=5.0)
    parser.add_argument("--out", default="reports/regime_short")
    args = parser.parse_args()

    daily = pd.read_csv(args.daily, index_col=0, parse_dates=True)
    market = load_daily_frame("MTX", Path(args.bars_dir), date(2023, 1, 3), daily.index[-1].date())["close"]
    market.index = pd.to_datetime(market.index)
    market = market.reindex(daily.index).ffill()
    mtx_ret = market.pct_change(fill_method=None).fillna(0.0)
    risk_off = (market <= market.rolling(100).mean()).shift(1).fillna(False)
    # short return applies to next day's MTX return; 50% notional
    short_ret = -args.short_weight * mtx_ret.where(risk_off, 0.0)
    # cost on entry/exit of short sleeve
    changes = risk_off.astype(int).diff().abs().fillna(0.0)
    short_ret -= changes * args.cost_bps / 10000.0 * args.short_weight
    combined = daily["strategy_return"].fillna(0.0) + short_ret
    base = daily["strategy_return"].fillna(0.0)
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {"version": "long_only", **perf(base)},
            {"version": "long_plus_short_mtx", **perf(combined)},
        ]
    ).to_csv(out / "metrics.csv", index=False, encoding="utf-8")
    pd.DataFrame(
        {
            "long_only": base,
            "long_plus_short_mtx": combined,
            "benchmark": daily["benchmark_return"],
            "short_sleeve": short_ret,
        }
    ).to_csv(out / "daily.csv", encoding="utf-8")
    print("full", perf(base), perf(combined))
    for label, a, b in [("bear_2024_2025", "2024-05-28", "2025-04-09"), ("full", None, None)]:
        if a:
            x = base.loc[a:b]; y = combined.loc[a:b]
        else:
            x, y = base, combined
        print(label, "long", round((1+x).prod()-1,4), "long+short", round((1+y).prod()-1,4))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
