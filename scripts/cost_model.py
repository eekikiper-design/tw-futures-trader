#!/usr/bin/env python3
"""依契約規格估算每邊交易成本 bps。"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import yaml

from tw_futures.costs import per_side_fee_twd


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
        fee = per_side_fee_twd(code, notional, commission)
        slippage = tick * mult * cfg["cost"]["slippage_ticks_per_side"]
        total = fee["broker_commission_twd"] + fee["exchange_clearing_twd"] + fee["tax_twd"] + slippage
        rows.append({
            "market": code, "name": spec["name"], "price": round(price, 2),
            "multiplier": mult, "notional_twd": round(notional, 0),
            "commission_twd": round(fee["broker_commission_twd"], 1),
            "exchange_clearing_twd": round(fee["exchange_clearing_twd"], 2),
            "tax_twd": round(fee["tax_twd"], 1),
            "slippage_twd": round(slippage, 1),
            "delivery_fee_twd": round(fee["delivery_fee_twd"], 2),
            "cost_bps_per_side": round(total / notional * 10000, 2),
        })
    frame = pd.DataFrame(rows)
    out = Path("reports/cost_model"); out.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out / "costs.csv", index=False, encoding="utf-8")
    print(frame.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
