#!/usr/bin/env python3
"""依契約調整事件，對股票期貨連續合約做後向調整，輸出到 continuous_adj（不覆蓋原檔）。"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from tw_futures.adjustment import adjustment_dates, back_adjust


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--continuous-dir", default="data/taifex/continuous")
    parser.add_argument("--out", default="data/taifex/continuous_adj")
    args = parser.parse_args()
    src = Path(args.continuous_dir); out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    adjusted = 0; symbols = 0
    for path in sorted(src.glob("*.csv")):
        df = pd.read_csv(path, parse_dates=["date"]).set_index("date").sort_index()
        contract = str(df.get("contract", pd.Series(["?"] * len(df))).iloc[0]) if "contract" in df.columns else ""
        dates = adjustment_dates(path.stem, contract)
        out_df = back_adjust(df, dates)
        out_df.reset_index().to_csv(out / path.name, index=False, encoding="utf-8")
        symbols += 1
        if dates:
            adjusted += 1
    print(f"symbols={symbols} adjusted={adjusted} -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
