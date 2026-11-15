#!/usr/bin/env python3
"""依契約規格估算每邊交易成本 bps。"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import yaml


def main() -> int:
    cfg = yaml.safe_load(Path("config/portfolio.yaml").read_text(encoding="utf-8"))
    rows = []
    for code, spec in cfg["markets"].items():
        path = Path(f"data/taifex/index/{code}_rolladj.csv")
        df = pd.read_csv(path)
        price = float(df.close.iloc[-1])
        mult = float(spec["multiplier_twd"]); tick = float(spec["tick_points"])
        notional = price * mult
        commission = cfg["cost"]["commission_twd_per_side"]
        tax = notional * cfg["cost"]["tax_rate"]
        slippage = tick * mult * cfg["cost"]["slippage_ticks_per_side"]
        total = commission + tax + slippage
        rows.append({
            "market": code, "name": spec["name"], "price": round(price, 2),
            "multiplier": mult, "notional_twd": round(notional, 0),
            "commission_twd": round(commission, 1), "tax_twd": round(tax, 1),
            "slippage_twd": round(slippage, 1), "cost_bps_per_side": round(total / notional * 10000, 2),
        })
    frame = pd.DataFrame(rows)
    out = Path("reports/cost_model"); out.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out / "costs.csv", index=False, encoding="utf-8")
    print(frame.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
