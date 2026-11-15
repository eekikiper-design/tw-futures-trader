#!/usr/bin/env python3
"""FinMind vs TWSE T86 overlap 對帳。"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd


COLUMNS = [
    "foreign_net_shares",
    "trust_net_shares",
    "dealer_net_shares",
    "total_net_shares",
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--finmind", default="data/finmind/all.csv")
    parser.add_argument("--t86", default="data/twse/history/t86_all.csv")
    parser.add_argument("--out", default="reports/finmind_overlap")
    args = parser.parse_args()

    fm = pd.read_csv(args.finmind)
    tw = pd.read_csv(args.t86)
    fm["date"] = fm["date"].astype(str)
    tw["date"] = tw["date"].astype(str)
    merged = fm.merge(tw, on=["date", "symbol"], suffixes=("_fm", "_tw"), how="inner")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if merged.empty:
        print("no overlap")
        return 1

    rows = []
    for column in COLUMNS:
        a = merged[f"{column}_fm"].astype(float)
        b = merged[f"{column}_tw"].astype(float)
        diff = a - b
        denom = b.abs().replace(0, np.nan)
        rows.append(
            {
                "column": column,
                "rows": len(merged),
                "exact": int((diff.abs() < 1e-9).sum()),
                "within_1_share": int((diff.abs() <= 1).sum()),
                "mean_abs_diff": float(diff.abs().mean()),
                "median_abs_diff": float(diff.abs().median()),
                "corr": float(a.corr(b)),
                "sign_agree": float((np.sign(a) == np.sign(b)).mean()),
                "mean_t86": float(b.mean()),
                "mean_finmind": float(a.mean()),
            }
        )
    summary = pd.DataFrame(rows)
    summary.to_csv(out / "summary.csv", index=False, encoding="utf-8")

    merged["max_abs_diff"] = merged[[f"{c}_fm" for c in COLUMNS]].sub(
        merged[[f"{c}_tw" for c in COLUMNS]].values
    ).abs().max(axis=1)
    mismatches = merged.sort_values("max_abs_diff", ascending=False).head(30)
    keep = ["date", "symbol", "max_abs_diff"] + [
        f"{c}_{s}" for c in COLUMNS for s in ("fm", "tw")
    ]
    mismatches[keep].to_csv(out / "mismatches.csv", index=False, encoding="utf-8")

    lines = [
        "# FinMind vs TWSE T86 overlap",
        "",
        f"Overlap rows: {len(merged)}",
        f"Dates: {merged.date.nunique()}  Symbols: {merged.symbol.nunique()}",
        "",
        "| Column | Exact | ±1 share | Mean abs diff | Median abs diff | Corr | Sign agree |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        lines.append(
            f"| {row['column']} | {row['exact']} | {row['within_1_share']} | "
            f"{row['mean_abs_diff']:,.0f} | {row['median_abs_diff']:,.0f} | "
            f"{row['corr']:.4f} | {row['sign_agree']:.2%} |"
        )
    lines += ["", "Top mismatches: `mismatches.csv`"]
    (out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
