#!/usr/bin/env python3
"""Phase 3 CLI wrapper：trend ensemble pipeline。"""

from __future__ import annotations

import argparse
from pathlib import Path

from tw_futures.research.pipeline import TrendExperiment, write_result
from tw_futures.research.trend import TrendConfig


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--markets", default="TX,TF,XIF,GTF")
    parser.add_argument("--target-vol", type=float, default=0.15)
    parser.add_argument("--portfolio-vol", type=float, default=0.10)
    parser.add_argument("--cost-bps", type=float, default=2.0)
    parser.add_argument("--data-dir", default="data/taifex/index")
    parser.add_argument("--out", default="reports/agent_research/phase3_trend")
    args = parser.parse_args()
    cfg = TrendConfig(
        markets=[m.strip() for m in args.markets.split(",") if m.strip()],
        target_vol=args.target_vol,
        portfolio_vol=args.portfolio_vol,
        cost_bps=args.cost_bps,
        data_dir=args.data_dir,
    )
    result = TrendExperiment("trend_ensemble", cfg).run()
    path = write_result(result, Path(args.out))
    print("wrote", path)
    print(result["metrics"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
