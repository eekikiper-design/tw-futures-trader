#!/usr/bin/env python3
"""D1 exit5: walk-forward + CSCV/PBO + Deflated Sharpe."""

from __future__ import annotations

import itertools
import math
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

from research_d1_exit import portfolio
from trend_ensemble import metrics

EXITS = [5, 10, 15, 20, 30, 40]


def sharpe(x):
    x = x.dropna()
    return float(x.mean() / x.std(ddof=1) * math.sqrt(252)) if len(x) > 1 and x.std(ddof=1) > 0 else 0.0


def perf(x):
    x = x.dropna(); eq = (1 + x).cumprod(); years = len(x) / 252; dd = eq / eq.cummax() - 1
    return {"total_return": float(eq.iloc[-1] - 1), "cagr": float(eq.iloc[-1] ** (1 / years) - 1), "sharpe": sharpe(x), "max_drawdown": float(dd.min())}


def cscv(rets: pd.DataFrame, blocks: int = 16):
    b = np.array_split(np.arange(len(rets)), blocks); combos = list(itertools.combinations(range(blocks), blocks // 2))
    pbo = 0; ranks = []; chosen = []
    for combo in combos:
        is_idx = np.concatenate([b[i] for i in combo]); oos_idx = np.concatenate([b[i] for i in range(blocks) if i not in combo])
        is_sr = rets.iloc[is_idx].apply(sharpe).to_numpy(); oos_sr = rets.iloc[oos_idx].apply(sharpe).to_numpy()
        best = int(np.argmax(is_sr)); rank = int((oos_sr > oos_sr[best]).sum() + 1)
        ranks.append(rank); chosen.append(best)
        if rank > rets.shape[1] / 2: pbo += 1
    return pbo / len(combos), float(np.mean(ranks)), np.bincount(chosen, minlength=rets.shape[1]) / len(combos)


def deflated(x: pd.Series, trials: np.ndarray):
    x = x.dropna(); T = len(x); sr = x.mean() / x.std(ddof=1)
    skew = float(x.skew()); kurt = float(x.kurtosis() + 3); var = float(np.var(trials, ddof=1)); n = len(trials)
    nd = NormalDist(); gamma = 0.5772156649
    sr0 = math.sqrt(var) * ((1 - gamma) * nd.inv_cdf(1 - 1 / n) + gamma * nd.inv_cdf(1 - 1 / (n * math.e)))
    denom = math.sqrt(max(1e-12, 1 - skew * sr + (kurt - 1) / 4 * sr * sr))
    return float(sr0 * math.sqrt(252)), float(sr * math.sqrt(252)), float(nd.cdf((sr - sr0) * math.sqrt(T - 1) / denom))


def main() -> int:
    rets = pd.DataFrame({f"exit_{n}": portfolio(n) for n in EXITS}).dropna()
    out = Path("reports/agent_research/2026-11-16_D1_pbo"); out.mkdir(parents=True, exist_ok=True)
    rets.to_csv(out / "returns.csv", encoding="utf-8")
    pd.DataFrame([{"exit": n, **perf(rets[f"exit_{n}"])} for n in EXITS]).to_csv(out / "metrics.csv", index=False, encoding="utf-8")
    folds = [("2015-01-05", "2018-12-31", "2019-01-02", "2020-12-31"),
             ("2015-01-05", "2020-12-31", "2021-01-04", "2022-12-30"),
             ("2015-01-05", "2022-12-30", "2023-01-03", "2024-12-31"),
             ("2015-01-05", "2024-12-31", "2025-01-02", "2026-11-13")]
    oos = []; rows = []
    for a, b, c, d in folds:
        train = rets.loc[a:b]; test = rets.loc[c:d]
        sr = train.apply(sharpe); chosen = sr.idxmax()
        oos.append(test[chosen]); rows.append({"train": f"{a}~{b}", "test": f"{c}~{d}", "chosen": chosen, "train_sharpe": float(sr[chosen]), "test_sharpe": sharpe(test[chosen]), "test_return": perf(test[chosen])["total_return"]})
    wf = pd.DataFrame(rows); wf.to_csv(out / "walkforward.csv", index=False, encoding="utf-8")
    oos = pd.concat(oos).sort_index()
    pbo, rank, freq = cscv(rets)
    full_sr = rets.apply(sharpe); daily = rets.apply(lambda s: s.mean() / s.std(ddof=1)); best = full_sr.idxmax(); sr0, sr, dsr = deflated(rets[best], daily.to_numpy())
    summary = {"pbo": pbo, "mean_oos_rank": rank, "best_full": best, "full_sharpe": float(full_sr[best]), "sr0": sr0, "dsr": dsr,
               "wf_oos_return": perf(oos)["total_return"], "wf_oos_cagr": perf(oos)["cagr"], "wf_oos_sharpe": perf(oos)["sharpe"], "wf_oos_mdd": perf(oos)["max_drawdown"]}
    pd.DataFrame([summary]).to_csv(out / "summary.csv", index=False, encoding="utf-8")
    print(wf.to_string(index=False)); print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
