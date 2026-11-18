#!/usr/bin/env python3
"""Implementation Shortfall 情境表（目前為假設，非真實成交）。"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from tw_futures.shortfall import scenario_table


def main() -> int:
    out = Path("reports/shortfall"); out.mkdir(parents=True, exist_ok=True)
    # TMF paper 範例
    tmf = scenario_table(ref_price=36327.0, tick=1.0, multiplier=10, qty=1, side="SELL", fee_twd=0.0)
    frame = pd.DataFrame(tmf)
    frame.to_csv(out / "shortfall_scenarios.csv", index=False, encoding="utf-8")
    print("TMF SELL 1 口, ref=36327, tick=1")
    print(frame.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
