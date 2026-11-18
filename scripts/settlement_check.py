#!/usr/bin/env python3
"""結算價對帳：比較連續合約到期收盤價與最後結算價。"""

from __future__ import annotations

import argparse
from pathlib import Path

from tw_futures.settlement import check_continuous


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--continuous-dir", default="data/taifex/continuous")
    parser.add_argument("--settlement-path", default="data/reference/final_settlement_price_ssf.csv")
    parser.add_argument("--out", default="reports/settlement_check")
    args = parser.parse_args()
    frame, summary = check_continuous(args.continuous_dir, args.settlement_path)
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out / "check.csv", index=False, encoding="utf-8")
    print(summary)
    if not frame.empty:
        print(frame[~frame.ok].head(10).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
