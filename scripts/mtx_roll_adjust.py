#!/usr/bin/env python3
"""MTX 近月 roll-adjusted 連續序列（移除 roll gap + 加 roll 成本）。"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--front", default="data/finmind/market/MTX_front.csv")
    parser.add_argument("--rolls", default="data/finmind/market/MTX_rolls.csv")
    parser.add_argument("--cost-bps", type=float, default=2.0)
    parser.add_argument("--out", default="data/market/MTX_rolladj.csv")
    args = parser.parse_args()
    front = pd.read_csv(args.front, parse_dates=["date"]).sort_values("date").reset_index(drop=True)
    rolls = pd.read_csv(args.rolls, parse_dates=["date"])
    roll_dates = set(rolls.date)
    front["raw_ret"] = front.close.pct_change().fillna(0)
    front["adj_ret"] = front.raw_ret
    for i, row in front.iterrows():
        if row.date in roll_dates:
            front.loc[i, "adj_ret"] = -args.cost_bps / 10000.0
    adj = [float(front.close.iloc[0])]
    for r in front.adj_ret.iloc[1:]:
        adj.append(adj[-1] * (1 + r))
    front["adj_close"] = adj
    factor = front.adj_close / front.close
    for col in ("open", "high", "low"):
        front[col] = front[col] * factor
    out = front[["date", "open", "high", "low", "close", "adj_close", "volume", "contract"]].copy()
    out["close"] = out["adj_close"]
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(args.out, index=False, encoding="utf-8")
    print("wrote", args.out, len(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
