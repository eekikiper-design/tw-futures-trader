#!/usr/bin/env python3
"""凍結 ensemble：walk-forward + CSCV/PBO + Deflated Sharpe。"""

from __future__ import annotations

import itertools
import math
import sys
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

sys.path.insert(0, "scripts")
import trend_ensemble as te  # noqa: E402

TARGETS = [0.08, 0.10, 0.12, 0.15, 0.18]
COST_BPS = 2.0


def build_returns(mtx):
    components = {
        "donchian_55_20": te.donchian(mtx, 55, 20),
        "tsmom_63": te.tsmom(mtx, 63),
        "tsmom_126": te.tsmom(mtx, 126),
        "ma_20_60": te.ma(mtx, 20, 60),
    }
    ensemble = sum(components.values()) / len(components)
    vol = mtx.ret.rolling(20).std() * np.sqrt(252)
    out = {}
    for target in TARGETS:
        scale = (target / vol).clip(upper=1.0).shift(1).fillna(0.0)
        pos = (ensemble * scale).clip(-1, 1)
        turnover = pos.diff().abs().fillna(pos.abs())
        out[f"vol_{int(target*100)}"] = pos * mtx.ret - turnover * COST_BPS / 10000
    return out


def sharpe(x):
    x = x.dropna()
    if len(x) < 2 or x.std(ddof=1) == 0:
        return 0.0
    return float(x.mean() / x.std(ddof=1) * math.sqrt(252))


def perf(x):
    x = x.dropna(); eq = (1 + x).cumprod(); years = len(x) / 252; dd = eq / eq.cummax() - 1
    return {"total_return": float(eq.iloc[-1] - 1), "cagr": float(eq.iloc[-1] ** (1 / years) - 1), "sharpe": sharpe(x), "max_drawdown": float(dd.min())}


def cscv_pbo(rets: pd.DataFrame, blocks: int = 16):
    n = rets.shape[1]
    idx_blocks = np.array_split(np.arange(len(rets)), blocks)
    combos = list(itertools.combinations(range(blocks), blocks // 2))
    pbo = 0; ranks = []; chosen = []
    for combo in combos:
        is_idx = np.concatenate([idx_blocks[i] for i in combo])
        oos_idx = np.concatenate([idx_blocks[i] for i in range(blocks) if i not in combo])
        is_sr = rets.iloc[is_idx].apply(sharpe).to_numpy()
        oos_sr = rets.iloc[oos_idx].apply(sharpe).to_numpy()
        best = int(np.argmax(is_sr))
        chosen.append(best)
        rank = int((oos_sr > oos_sr[best]).sum() + 1)  # 1 = best
        ranks.append(rank)
        if rank > n / 2:
            pbo += 1
    return pbo / len(combos), np.mean(ranks), np.bincount(chosen, minlength=n) / len(combos)


def deflated_sharpe(x: pd.Series, trial_srs: np.ndarray):
    x = x.dropna(); T = len(x); sr = x.mean() / x.std(ddof=1)
    skew = float(pd.Series(x).skew()); kurt = float(pd.Series(x).kurtosis() + 3)
    var_sr = float(np.var(trial_srs, ddof=1))
    n = len(trial_srs)
    gamma = 0.5772156649
    nd = NormalDist()
    sr0 = math.sqrt(var_sr) * ((1 - gamma) * nd.inv_cdf(1 - 1 / n) + gamma * nd.inv_cdf(1 - 1 / (n * math.e)))
    denom = math.sqrt(max(1e-12, 1 - skew * sr + (kurt - 1) / 4 * sr * sr))
    dsr = nd.cdf((sr - sr0) * math.sqrt(T - 1) / denom)
    return float(sr0 * math.sqrt(252)), float(sr * math.sqrt(252)), float(dsr)


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--price-file", default="data/finmind/market/MTX_front.csv")
    args = parser.parse_args()
    mtx = te.load_mtx(args.price_file)
    rets = pd.DataFrame(build_returns(mtx))
    out = Path("reports/ensemble_validation"); out.mkdir(parents=True, exist_ok=True)
    rets.to_csv(out / "returns.csv", encoding="utf-8")

    # anchored walk-forward: choose target vol on train, test next 2y
    folds = [("2015-01-05", "2018-12-31", "2019-01-02", "2020-12-31"),
             ("2015-01-05", "2020-12-31", "2021-01-04", "2022-12-30"),
             ("2015-01-05", "2022-12-30", "2023-01-03", "2024-12-31"),
             ("2015-01-05", "2024-12-31", "2025-01-02", "2026-11-13")]
    oos = []; rows = []
    for trs, tre, tes, tee in folds:
        train = rets.loc[trs:tre]; test = rets.loc[tes:tee]
        sr = train.apply(sharpe); chosen = sr.idxmax()
        oos.append(test[chosen]); rows.append({"train": f"{trs}~{tre}", "test": f"{tes}~{tee}", "chosen": chosen, "train_sharpe": float(sr[chosen]), "test_sharpe": sharpe(test[chosen]), "test_return": perf(test[chosen])["total_return"]})
    oos = pd.concat(oos).sort_index()
    wf = pd.DataFrame(rows); wf.to_csv(out / "walkforward.csv", index=False, encoding="utf-8")

    pbo, mean_rank, freq = cscv_pbo(rets)
    full_sr = rets.apply(sharpe)
    full_daily = rets.apply(lambda s: s.mean() / s.std(ddof=1))
    chosen = full_sr.idxmax()
    sr0, sr, dsr = deflated_sharpe(rets[chosen], full_daily.to_numpy())
    summary = {
        "pbo": pbo, "mean_oos_rank": mean_rank, "best_full": chosen,
        "full_sharpe": sr, "sr0": sr0, "dsr": dsr,
        "wf_oos_return": perf(oos)["total_return"], "wf_oos_cagr": perf(oos)["cagr"], "wf_oos_sharpe": perf(oos)["sharpe"], "wf_oos_mdd": perf(oos)["max_drawdown"],
    }
    pd.DataFrame([summary]).to_csv(out / "summary.csv", index=False, encoding="utf-8")
    print(wf.to_string(index=False))
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
