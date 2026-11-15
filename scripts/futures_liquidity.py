#!/usr/bin/env python3
"""建立股票期貨 20 日成交量/OI 流動性面板。"""

from __future__ import annotations

from pathlib import Path

import pandas as pd


def main() -> int:
    rows = []
    for path in sorted(Path("data/taifex/continuous").glob("*.csv")):
        df = pd.read_csv(path, parse_dates=["date"]).sort_values("date")
        if "oi" not in df.columns:
            continue
        df["avg_volume_20d"] = df["volume"].rolling(20, min_periods=10).mean()
        df["avg_oi_20d"] = df["oi"].rolling(20, min_periods=10).mean()
        symbol = path.stem
        for _, r in df.dropna(subset=["avg_volume_20d", "avg_oi_20d"]).iterrows():
            rows.append({
                "date": r["date"].date().isoformat(),
                "symbol": symbol,
                "avg_volume_20d": float(r.avg_volume_20d),
                "avg_oi_20d": float(r.avg_oi_20d),
            })
    panel = pd.DataFrame(rows)
    panel.to_csv("data/taifex/liquidity_panel.csv", index=False, encoding="utf-8")
    print("rows", len(panel), "symbols", panel.symbol.nunique(), "dates", panel.date.min(), panel.date.max())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
