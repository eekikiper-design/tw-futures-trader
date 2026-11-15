#!/usr/bin/env python3
"""TMF 微型台指小資金 paper 目標部位（不下單）。"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import yaml

from trend_ensemble import donchian, load_mtx, ma, metrics, tsmom

CFG = yaml.safe_load(Path("config/paper_small.yaml").read_text(encoding="utf-8"))


def main() -> int:
    mtx = load_mtx("data/taifex/index/TMF_rolladj.csv")
    comp = {
        "dc": donchian(mtx, 55, 20),
        "t63": tsmom(mtx, 63),
        "t126": tsmom(mtx, 126),
        "ma": ma(mtx, 20, 60),
    }
    signal = sum(comp.values()) / len(comp)
    vol = mtx.ret.rolling(20).std() * (252 ** 0.5)
    scale = (CFG["target_vol"] / vol).clip(upper=1.0).shift(1).fillna(0.0)
    pos = (signal * scale).clip(-1, 1)
    turnover = pos.diff().abs().fillna(pos.abs())
    net = pos * mtx.ret - turnover * 2 / 10000
    asof = mtx.index[-1]
    weight = float(pos.iloc[-1])
    price = float(mtx.close.iloc[-1])
    mult = float(CFG["multiplier_twd"])
    contract_notional = price * mult
    target_value = abs(weight) * CFG["capital_twd"]
    raw_contracts = target_value / contract_notional
    contracts = int(round(raw_contracts))
    if raw_contracts > 0 and contracts == 0 and contract_notional <= CFG["capital_twd"]:
        contracts = 1
    actual_weight = (contracts * contract_notional / CFG["capital_twd"]) * (1 if weight > 0 else -1)
    rows = [{
        "asof": asof.strftime("%Y-%m-%d"), "market": CFG["market"], "name": CFG["name"],
        "side": "BUY" if weight > 0 else "SELL", "target_weight": round(weight, 4),
        "actual_weight": round(actual_weight, 4), "weight_error": round(actual_weight - weight, 4),
        "price": round(price, 2), "multiplier": mult,
        "contract_notional_twd": round(contract_notional, 0),
        "contracts": contracts, "notional_twd": round(contracts * contract_notional, 0),
    }]
    out = Path("reports/paper"); out.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(rows)
    frame.to_csv(out / "small_capital_orders.csv", index=False, encoding="utf-8")
    state = {
        "asof": asof.strftime("%Y-%m-%d"), "market": CFG["market"], "capital_twd": CFG["capital_twd"],
        "target_weight": weight, "actual_weight": actual_weight, "contracts": contracts,
        "executable": contracts > 0, "mode": "PAPER_ONLY_NOT_SENT",
        "backtest": {**metrics(net), "days": len(net), "start": mtx.index[0].strftime("%Y-%m-%d")},
    }
    (out / "small_capital_state.json").write_text(json.dumps(state, indent=2), encoding="utf-8")
    print(frame.to_string(index=False))
    print(json.dumps(state, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
