#!/usr/bin/env python3
"""產生 paper 目標部位/委託單（不下單）。"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import yaml

from multi_market_portfolio import MARKETS, market_position

CONFIG = yaml.safe_load(Path("config/portfolio.yaml").read_text(encoding="utf-8"))


def main() -> int:
    positions = {}; dates = []
    for code in MARKETS:
        pos, _ = market_position(code, 0.15)
        positions[code] = pos
        if len(pos.dropna()):
            dates.append(pos.dropna().index[-1])
    asof = max(dates)
    rows = []; orders = []
    # use all4 formula on most recent aligned date; missing markets 0
    for code in ("TX", "TF", "XIF", "GTF"):
        pos = positions[code]
        if asof not in pos.index or pd.isna(pos.loc[asof]):
            continue
        weight = float(pos.loc[asof]) / len(MARKETS)
        df = pd.read_csv(f"data/taifex/index/{code}_rolladj.csv")
        price = float(df[df.date == asof.strftime("%Y-%m-%d")]["close"].iloc[-1]) if (df.date == asof.strftime("%Y-%m-%d")).any() else float(df.close.iloc[-1])
        mult = CONFIG["markets"][code]["multiplier_twd"]
        contract_notional = price * mult
        contracts = int(abs(weight) * CONFIG["capital_twd"] / contract_notional)
        min_capital = contract_notional / abs(weight) if abs(weight) > 0 else float("nan")
        rows.append({
            "asof": asof.strftime("%Y-%m-%d"), "market": code,
            "name": CONFIG["markets"][code]["name"],
            "side": "BUY" if weight > 0 else "SELL",
            "weight": round(weight, 4), "price": round(price, 2),
            "multiplier": mult, "contract_notional_twd": round(contract_notional, 0),
            "contracts_at_capital": contracts,
            "min_capital_for_1_contract_twd": round(min_capital, 0) if min_capital == min_capital else None,
        })
        if contracts > 0:
            orders.append({
                "asof": asof.strftime("%Y-%m-%d"), "market": code,
                "name": CONFIG["markets"][code]["name"],
                "side": "BUY" if weight > 0 else "SELL",
                "contracts": contracts, "price": round(price, 2),
                "notional_twd": round(contracts * contract_notional, 0),
            })
    out = Path("reports/paper"); out.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(rows)
    frame.to_csv(out / "paper_targets.csv", index=False, encoding="utf-8")
    pd.DataFrame(orders).to_csv(out / "paper_orders.csv", index=False, encoding="utf-8")
    required = frame["min_capital_for_1_contract_twd"].dropna().max() if len(frame) else None
    state = {"asof": asof.strftime("%Y-%m-%d"), "capital_twd": CONFIG["capital_twd"], "orders": len(orders), "required_capital_twd": required, "executable": len(orders) > 0, "mode": "PAPER_ONLY_NOT_SENT"}
    (out / "paper_state.json").write_text(json.dumps(state, indent=2), encoding="utf-8")
    print(frame.to_string(index=False)); print(state)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
