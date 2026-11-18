#!/usr/bin/env python3
"""常規驗證 gate：config → data → gap → settlement → baseline → stress。"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from tw_futures.project_config import load_project_config, ProjectConfigError
from tw_futures.research.trend import TrendConfig, ensemble_position, load_market_frame, performance, portfolio_returns
from tw_futures.adjustment import adjustment_dates
from tw_futures.settlement import check_continuous

MARKETS = ["TX", "TF", "XIF", "GTF"]
ROOT = Path(__file__).resolve().parents[1]


def _latest_json(path: str) -> dict:
    p = ROOT / path
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def check_config() -> dict:
    try:
        cfg = load_project_config(ROOT / "config/project.yaml")
        return {"name": "config", "status": "ok", "detail": f"capital={cfg.risk.get('capital_twd')}"}
    except ProjectConfigError as exc:
        return {"name": "config", "status": "fail", "detail": str(exc)}


def check_data() -> dict:
    dh = _latest_json("reports/data_health/latest.json")
    overall = dh.get("overall", "missing")
    status = "ok" if overall == "OK" else ("warn" if overall in ("WARN", "missing") else "fail")
    return {"name": "data_health", "status": status, "detail": overall}


def check_gap() -> dict:
    orig_dir = ROOT / "data/taifex/continuous"; adj_dir = ROOT / "data/taifex/continuous_adj"
    residual = 0; checked = 0
    for path in sorted(orig_dir.glob("*.csv")):
        adj_path = adj_dir / path.name
        if not adj_path.exists():
            continue
        orig = pd.read_csv(path, parse_dates=["date"]).set_index("date").sort_index()
        adj = pd.read_csv(adj_path, parse_dates=["date"]).set_index("date").sort_index()
        contract = str(orig.get("contract", pd.Series(["?"] * len(orig))).iloc[0]) if "contract" in orig.columns else ""
        for d in adjustment_dates(path.stem, contract):
            if d not in orig.index:
                continue
            before = orig.index[orig.index < d]
            if len(before) == 0:
                continue
            prev = before[-1]
            g1 = float(adj.loc[d, "close"]) / float(adj.loc[prev, "close"]) - 1
            checked += 1
            if abs(g1) > 0.01:
                residual += 1
    status = "ok" if residual == 0 else "fail"
    return {"name": "gap", "status": status, "detail": f"checked={checked}, residual>1%={residual}"}


def check_settlement() -> dict:
    frame, summary = check_continuous(ROOT / "data/taifex/continuous", ROOT / "data/reference/final_settlement_price_ssf.csv")
    mismatched = int(summary["mismatched"])
    status = "warn" if mismatched > 20 else "ok"
    return {"name": "settlement", "status": status, "detail": f"checked={summary['checked']}, mismatched={mismatched}"}


def baseline_net():
    pos, ret = {}, {}
    for c in MARKETS:
        df = load_market_frame(ROOT / f"data/taifex/index/{c}_rolladj.csv")
        pos[c] = ensemble_position(df, 0.15)
        ret[c] = df.ret
    return portfolio_returns(pos, ret, 0.10, 2.0)


def check_baseline() -> dict:
    net = baseline_net()
    full = performance(net); oos = performance(net.loc["2022-01-01":])
    ok = full["sharpe"] > 1.5 and oos["sharpe"] > 1.0 and full["max_drawdown"] > -0.20
    return {"name": "baseline", "status": "ok" if ok else "fail", "detail": {"full_sharpe": round(full["sharpe"], 3), "oos_sharpe": round(oos["sharpe"], 3), "mdd": round(full["max_drawdown"], 4)}}


def _stats(r):
    r = r[~np.isnan(r)]
    eq = (1 + r).cumprod(); years = len(r) / 252; dd = eq / np.maximum.accumulate(eq) - 1
    return {"sharpe": float(r.mean() / r.std(ddof=1) * np.sqrt(252)) if r.std(ddof=1) > 0 else 0.0, "max_drawdown": float(dd.min())}


def _bootstrap(r, trials, block, seed):
    arr = r.to_numpy(); n = len(arr); rng = np.random.default_rng(seed)
    out = []
    nblocks = n // block + 1
    for _ in range(trials):
        starts = rng.integers(0, n - block + 1, size=nblocks)
        sample = np.concatenate([arr[s:s + block] for s in starts])[:n]
        out.append(_stats(sample))
    return out


def check_stress(trials: int) -> dict:
    net = baseline_net()
    tr = _bootstrap(net, trials, 10, 7)
    sharpes = [t["sharpe"] for t in tr]; dd = [t["max_drawdown"] for t in tr]
    p_neg = float(sum(s < 0 for s in sharpes)) / len(sharpes)
    p_bad_dd = float(sum(d < -0.15 for d in dd)) / len(dd)
    ok = p_neg < 0.05 and p_bad_dd < 0.05
    return {"name": "stress", "status": "ok" if ok else "warn", "detail": {"p_sharpe_lt0": round(p_neg, 4), "p_mdd_lt_minus15pct": round(p_bad_dd, 4)}}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stress-trials", type=int, default=200)
    parser.add_argument("--out", default="reports/validation")
    args = parser.parse_args()
    checks = [check_config(), check_data(), check_gap(), check_settlement(), check_baseline(), check_stress(args.stress_trials)]
    statuses = [c["status"] for c in checks]
    passed = "fail" not in statuses
    report = {"generated_at": datetime.now().astimezone().isoformat(timespec="seconds"), "passed": passed, "checks": checks}
    out = ROOT / args.out; out.mkdir(parents=True, exist_ok=True)
    (out / "validation_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    for c in checks:
        print(f"[{c['status'].upper():4}] {c['name']}: {c['detail']}")
    print("PASSED" if passed else "FAILED")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
