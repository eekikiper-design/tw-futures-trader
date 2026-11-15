#!/usr/bin/env python3
"""每日 TMF paper 記錄（只記錄，不下單）。"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import pandas as pd
import yaml

from trend_ensemble import donchian, load_mtx, ma, tsmom

CFG = yaml.safe_load(Path("config/paper_small.yaml").read_text(encoding="utf-8"))
OUT = Path("reports/paper")


def build_record(fill_price: float | None, note: str) -> dict:
    mtx = load_mtx("data/taifex/index/TMF_rolladj.csv")
    comp = {"dc": donchian(mtx, 55, 20), "t63": tsmom(mtx, 63), "t126": tsmom(mtx, 126), "ma": ma(mtx, 20, 60)}
    signal = sum(comp.values()) / len(comp)
    vol = mtx.ret.rolling(20).std() * (252 ** 0.5)
    scale = (CFG["target_vol"] / vol).clip(upper=1.0).shift(1).fillna(0.0)
    pos = (signal * scale).clip(-1, 1)
    asof = mtx.index[-1]
    weight = float(pos.iloc[-1])
    ref_price = float(mtx.close.iloc[-1])
    execute_price = float(fill_price) if fill_price else ref_price
    mult = float(CFG["multiplier_twd"])
    contract_notional = ref_price * mult
    target_value = abs(weight) * CFG["capital_twd"]
    raw_contracts = target_value / contract_notional
    contracts = int(round(raw_contracts))
    if raw_contracts > 0 and contracts == 0 and contract_notional <= CFG["capital_twd"]:
        contracts = 1
    actual_weight = (contracts * execute_price * mult / CFG["capital_twd"]) * (1 if weight > 0 else -1)
    return {
        "recorded_at": datetime.now().isoformat(timespec="seconds"),
        "asof": asof.strftime("%Y-%m-%d"),
        "market": CFG["market"],
        "name": CFG["name"],
        "mode": "PAPER_ONLY_NOT_SENT",
        "side": "BUY" if weight > 0 else ("SELL" if weight < 0 else "FLAT"),
        "target_weight": round(weight, 4),
        "actual_weight": round(actual_weight, 4),
        "weight_error": round(actual_weight - weight, 4),
        "contracts": contracts,
        "ref_price": round(ref_price, 2),
        "fill_price": round(execute_price, 2) if fill_price else None,
        "fill_status": "filled" if fill_price else "pending",
        "contract_notional_twd": round(contract_notional, 0),
        "target_value_twd": round(target_value, 0),
        "notional_twd": round(contracts * execute_price * mult, 0),
        "capital_twd": CFG["capital_twd"],
        "note": note,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fill-price", type=float, default=None)
    parser.add_argument("--note", default="")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    record = build_record(args.fill_price, args.note)
    path = OUT / "daily_log.jsonl"
    rows = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
                if row.get("asof") != record["asof"]:
                    rows.append(row)
            except Exception:
                continue
    rows.append(record)
    rows.sort(key=lambda r: r.get("asof", ""))
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    pd.DataFrame(rows).to_csv(OUT / "daily_log.csv", index=False, encoding="utf-8")
    (OUT / "paper_state.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
