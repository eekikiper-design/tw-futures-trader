#!/usr/bin/env python3
"""蒙地卡羅 bootstrap + 壓力測試（baseline multi-market trend ensemble）。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from tw_futures.research.trend import TrendConfig, ensemble_position, load_market_frame, performance, portfolio_returns

MARKETS = ["TX", "TF", "XIF", "GTF"]


def load() -> tuple[pd.DataFrame, pd.DataFrame, pd.Series]:
    pos, ret = {}, {}
    for c in MARKETS:
        df = load_market_frame(f"data/taifex/index/{c}_rolladj.csv")
        pos[c] = ensemble_position(df, 0.15)
        ret[c] = df.ret
    net = portfolio_returns(pos, ret, 0.10, 2.0)
    return pd.DataFrame(pos), pd.DataFrame(ret), net


def stats(r: np.ndarray) -> dict:
    r = r[~np.isnan(r)]
    eq = (1 + r).cumprod(); years = len(r) / 252; dd = eq / np.maximum.accumulate(eq) - 1
    return {
        "cagr": float(eq[-1] ** (1 / years) - 1) if years > 0 else 0.0,
        "sharpe": float(r.mean() / r.std(ddof=1) * np.sqrt(252)) if r.std(ddof=1) > 0 else 0.0,
        "max_drawdown": float(dd.min()),
    }


def block_bootstrap(r: pd.Series, trials: int, block: int, seed: int) -> list[dict]:
    arr = r.to_numpy(); n = len(arr); rng = np.random.default_rng(seed)
    out = []
    nblocks = n // block + 1
    for _ in range(trials):
        starts = rng.integers(0, n - block + 1, size=nblocks)
        sample = np.concatenate([arr[s:s + block] for s in starts])[:n]
        out.append(stats(sample))
    return out


def pct(xs: list[float], q: float) -> float:
    return float(np.quantile(xs, q))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=2000)
    parser.add_argument("--block", type=int, default=10)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--out", default="reports/monte_carlo_stress")
    args = parser.parse_args()
    P, R, net = load()
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)

    base_full = stats(net.to_numpy())
    base_oos = stats(net.loc["2022-01-01":].to_numpy())

    # 1) block bootstrap on full series
    trials = block_bootstrap(net, args.trials, args.block, args.seed)
    sharpes = [t["sharpe"] for t in trials]; dd = [t["max_drawdown"] for t in trials]
    bootstrap = {
        "sharpe_median": round(float(np.median(sharpes)), 3),
        "sharpe_p05": round(pct(sharpes, 0.05), 3),
        "sharpe_p95": round(pct(sharpes, 0.95), 3),
        "p_sharpe_lt0": round(float(np.mean([s < 0 for s in sharpes])), 4),
        "mdd_median": round(float(np.median(dd)), 4),
        "mdd_p05": round(pct(dd, 0.05), 4),
        "p_mdd_lt_minus15pct": round(float(np.mean([d < -0.15 for d in dd])), 4),
    }

    # 2) double cost
    cost4 = portfolio_returns(P.to_dict(), R.to_dict(), 0.10, 4.0)
    double_cost = stats(cost4.to_numpy())

    # 3) extra adverse slippage (each day subtract small random cost)
    rng = np.random.default_rng(args.seed + 1)
    slip = net - np.abs(rng.normal(0, 0.0005, len(net)))
    extra_slippage = stats(slip.to_numpy())

    # 4) volatility doubling on a 60-day OOS window (crisis path)
    oos = net.loc["2022-01-01":].copy()
    window = 60
    idx = oos.index.to_list()
    crisis = oos.copy()
    start = len(crisis) // 2
    seg = crisis.iloc[start:start + window]
    crisis.iloc[start:start + window] = seg * 2.0
    vol_double = stats(crisis.to_numpy())

    summary = {
        "base_full": base_full, "base_oos": base_oos,
        "bootstrap": bootstrap,
        "double_cost_4bps": double_cost,
        "extra_slippage_5bp": extra_slippage,
        "vol_double_60d_window": vol_double,
    }
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    pd.DataFrame(trials).to_csv(out / "bootstrap_trials.csv", index=False, encoding="utf-8")
    print("base_full", base_full)
    print("base_oos", base_oos)
    print("bootstrap", bootstrap)
    print("double_cost_4bps", double_cost)
    print("extra_slippage_5bp", extra_slippage)
    print("vol_double_60d_window", vol_double)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
