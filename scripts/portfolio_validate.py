#!/usr/bin/env python3
"""多市場 portfolio：walk-forward + CSCV/PBO + DSR。"""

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

MARKETS = ["TX", "TF", "XIF", "GTF"]
SETS = [
    ("all4", ["TX", "TF", "XIF", "GTF"]),
    ("tx_tf", ["TX", "TF"]),
    ("tx_xif", ["TX", "XIF"]),
    ("tx_tf_xif", ["TX", "TF", "XIF"]),
    ("tf_xif_gtf", ["TF", "XIF", "GTF"]),
]
TARGETS = [0.10, 0.12, 0.15]


def load() -> tuple[dict, dict]:
    pos, ret = {}, {}
    for code in MARKETS:
        df = te.load_mtx(f"data/taifex/index/{code}_rolladj.csv")
        comp = {"dc": te.donchian(df, 55, 20), "t63": te.tsmom(df, 63), "t126": te.tsmom(df, 126), "ma": te.ma(df, 20, 60)}
        sig = sum(comp.values()) / len(comp)
        vol = df.ret.rolling(20).std() * math.sqrt(252)
        scale = (TARGETS[-1] / vol).clip(upper=1.0).shift(1).fillna(0.0)
        pos[code] = (sig * scale).clip(-1, 1)
        ret[code] = df.ret
    return pos, ret


def portfolio_returns(pos: dict, ret: dict, members: list[str], target: float) -> pd.Series:
    idx = pos[members[0]].index
    p = pd.DataFrame({m: pos[m].reindex(idx).fillna(0) for m in members})
    r = pd.DataFrame({m: ret[m].reindex(idx).fillna(0) for m in members})
    raw = sum(p[m] * r[m] for m in members) / len(members)
    vol = raw.rolling(20).std() * math.sqrt(252)
    scale = (target / vol).clip(upper=1.0).shift(1).fillna(0.0)
    gross = (sum(p[m] for m in members) / len(members) * scale).clip(-1, 1)
    turnover = gross.diff().abs().fillna(gross.abs())
    return raw * scale - turnover * 2 / 10000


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


def deflated_sharpe(x: pd.Series, trials: np.ndarray) -> tuple[float, float]:
    x = x.dropna(); T = len(x); sr = x.mean() / x.std(ddof=1)
    skew = float(x.skew()); kurt = float(x.kurtosis() + 3); var = float(np.var(trials, ddof=1)); n = len(trials)
    nd = NormalDist(); gamma = 0.5772156649
    sr0 = math.sqrt(var) * ((1 - gamma) * nd.inv_cdf(1 - 1 / n) + gamma * nd.inv_cdf(1 - 1 / (n * math.e)))
    denom = math.sqrt(max(1e-12, 1 - skew * sr + (kurt - 1) / 4 * sr * sr))
    return float(sr0 * math.sqrt(252)), float(nd.cdf((sr - sr0) * math.sqrt(T - 1) / denom))


def main() -> int:
    pos, ret = load(); configs = {}
    for name, members in SETS:
        for target in TARGETS:
            configs[f"{name}_{int(target*100)}"] = portfolio_returns(pos, ret, members, target)
    rets = pd.DataFrame(configs).dropna()
    out = Path("reports/portfolio_validation"); out.mkdir(parents=True, exist_ok=True)
    rets.to_csv(out / "returns.csv", encoding="utf-8")
    rows = [{"config": k, **perf(v)} for k, v in configs.items()]
    pd.DataFrame(rows).sort_values("sharpe", ascending=False).to_csv(out / "metrics.csv", index=False, encoding="utf-8")
    # walk-forward config selection
    folds = [("2015-01-05", "2018-12-31", "2019-01-02", "2020-12-31"),
             ("2015-01-05", "2020-12-31", "2021-01-04", "2022-12-30"),
             ("2015-01-05", "2022-12-30", "2023-01-03", "2024-12-31"),
             ("2015-01-05", "2024-12-31", "2025-01-02", "2026-11-13")]
    oos = []; wf = []
    for a, b, c, d in folds:
        train = rets.loc[a:b]; test = rets.loc[c:d]
        sr = train.apply(sharpe); chosen = sr.idxmax()
        oos.append(test[chosen]); wf.append({"train": f"{a}~{b}", "test": f"{c}~{d}", "chosen": chosen, "train_sharpe": float(sr[chosen]), "test_sharpe": sharpe(test[chosen]), "test_return": perf(test[chosen])["total_return"]})
    oos = pd.concat(oos).sort_index(); wf = pd.DataFrame(wf); wf.to_csv(out / "walkforward.csv", index=False, encoding="utf-8")
    pbo, mean_rank, freq = cscv(rets)
    full_sr = rets.apply(sharpe)
    full_daily = rets.apply(lambda s: s.mean() / s.std(ddof=1))
    best = full_sr.idxmax(); sr0, dsr = deflated_sharpe(rets[best], full_daily.to_numpy())
    summary = {"pbo": pbo, "mean_oos_rank": mean_rank, "best_full": best, "full_sharpe": full_sr[best], "sr0": sr0, "dsr": dsr,
               "wf_oos_return": perf(oos)["total_return"], "wf_oos_cagr": perf(oos)["cagr"], "wf_oos_sharpe": perf(oos)["sharpe"], "wf_oos_mdd": perf(oos)["max_drawdown"]}
    pd.DataFrame([summary]).to_csv(out / "summary.csv", index=False, encoding="utf-8")
    print(wf.to_string(index=False)); print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
