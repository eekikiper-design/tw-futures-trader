#!/usr/bin/env python3
"""驗證 continuous_adj 是否消除契約調整跳空。"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from tw_futures.adjustment import adjustment_dates


def gap_at(df: pd.DataFrame, d: pd.Timestamp) -> float | None:
    if d not in df.index:
        return None
    before = df.index[df.index < d]
    if len(before) == 0:
        return None
    prev = before[-1]
    c0 = float(df.loc[prev, "close"]); c1 = float(df.loc[d, "close"])
    return (c1 / c0 - 1) if c0 else None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--orig-dir", default="data/taifex/continuous")
    parser.add_argument("--adj-dir", default="data/taifex/continuous_adj")
    parser.add_argument("--out", default="reports/adjustment_gap")
    args = parser.parse_args()
    orig_dir = Path(args.orig_dir); adj_dir = Path(args.adj_dir)
    rows = []
    for path in sorted(orig_dir.glob("*.csv")):
        adj_path = adj_dir / path.name
        if not adj_path.exists():
            continue
        orig = pd.read_csv(path, parse_dates=["date"]).set_index("date").sort_index()
        adj = pd.read_csv(adj_path, parse_dates=["date"]).set_index("date").sort_index()
        contract = str(orig.get("contract", pd.Series(["?"] * len(orig))).iloc[0]) if "contract" in orig.columns else ""
        dates = adjustment_dates(path.stem, contract)
        for d in dates:
            g0 = gap_at(orig, d); g1 = gap_at(adj, d)
            if g0 is None or g1 is None:
                continue
            rows.append({"symbol": path.stem, "contract": contract, "date": d.date().isoformat(), "gap_orig": round(g0, 6), "gap_adj": round(g1, 6), "gap_reduced": round(abs(g0) - abs(g1), 6)})
    frame = pd.DataFrame(rows)
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out / "gap_check.csv", index=False, encoding="utf-8")
    if frame.empty:
        print("no gaps to check")
        return 0
    print("checked", len(frame), "events")
    print("orig  gap abs: mean %.4f median %.4f max %.4f" % (frame.gap_orig.abs().mean(), frame.gap_orig.abs().median(), frame.gap_orig.abs().max()))
    print("adj   gap abs: mean %.4f median %.4f max %.4f" % (frame.gap_adj.abs().mean(), frame.gap_adj.abs().median(), frame.gap_adj.abs().max()))
    print("residual |adj gap| > 1%%:", int((frame.gap_adj.abs() > 0.01).sum()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
