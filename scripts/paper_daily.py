#!/usr/bin/env python3
"""每日 TMF paper 記錄（只記錄，不下單）。

⚠️ 狀態（2026-11-19 檢討）：
- 目前訊號是「趨勢 ensemble」（Donchian+TSMOM+MA），
  其中 Donchian/MA 已在台指期被驗證「無 edge」、趨勢 ensemble Sharpe 0.48。
- 本訊號定位是「低成本 beta + 風控 + 自動化」的「佔位」，
  不是「alpha」。若要驗證 VCP，應把此處訊號換成 VCP。
- 詳見 docs/research/STRATEGY_STATUS.md
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import pandas as pd
import yaml
from dotenv import load_dotenv
from tw_futures.notify import Notifier

load_dotenv(".env")

from trend_ensemble import donchian, load_mtx, ma, tsmom

CFG = yaml.safe_load(Path("config/paper_small.yaml").read_text(encoding="utf-8"))
OUT = Path("reports/paper")


def _side_sign(side: str) -> int:
    return 1 if side == "BUY" else (-1 if side == "SELL" else 0)


def compute_fill_event(prev: dict | None, rec: dict, multiplier: float) -> dict | None:
    if not prev:
        return None
    prev_qty = int(prev.get("contracts", 0)) * _side_sign(prev.get("side", "FLAT"))
    new_qty = int(rec.get("contracts", 0)) * _side_sign(rec.get("side", "FLAT"))
    if prev_qty == new_qty:
        return None
    entry = float(prev.get("fill_price") or prev.get("ref_price") or 0)
    exit_ = float(rec.get("fill_price") or rec.get("ref_price") or 0)
    closed = 0
    if prev_qty != 0 and (new_qty == 0 or (prev_qty > 0) != (new_qty > 0)):
        closed = abs(prev_qty)
    elif prev_qty != 0 and abs(new_qty) < abs(prev_qty):
        closed = abs(prev_qty) - abs(new_qty)
    pnl = closed * (exit_ - entry) * (1 if prev_qty > 0 else -1) * multiplier if closed else 0.0
    return {
        "asof": rec["asof"],
        "side": rec["side"],
        "prev_qty": prev_qty,
        "new_qty": new_qty,
        "closed_qty": closed,
        "entry_price": round(entry, 2),
        "exit_price": round(exit_, 2),
        "realized_pnl_twd": round(pnl, 2),
    }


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
    parser.add_argument("--simulate-fill", action="store_true")
    parser.add_argument("--note", default="")
    parser.add_argument("--notify", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    prev = None
    prev_path = OUT / "paper_state.json"
    if prev_path.exists():
        try:
            prev = json.loads(prev_path.read_text(encoding="utf-8"))
        except Exception:
            prev = None
    fill_price = args.fill_price
    simulate = args.simulate_fill and fill_price is None
    if simulate:
        # 先用 ref_price 模擬成交；後續再接 next-open 模擬
        fill_price = None
    record = build_record(fill_price, args.note)
    if simulate:
        record["fill_price"] = record["ref_price"]
        record["fill_status"] = "filled_simulated"
        record["note"] = (record["note"] + " simulate_fill").strip()
    # 1) fills：依 asof 去重後累積
    event = compute_fill_event(prev, record, float(CFG["multiplier_twd"]))
    fpath = OUT / "fills.jsonl"
    fexisting = []
    if fpath.exists():
        fexisting = [x for x in fpath.read_text(encoding="utf-8").splitlines() if x.strip()]
    fexisting = [x for x in fexisting if json.loads(x).get("asof") != record["asof"]]
    if event:
        fexisting.append(json.dumps(event, ensure_ascii=False))
    fpath.write_text("\n".join(fexisting) + ("\n" if fexisting else ""), encoding="utf-8")
    fills_frame = pd.DataFrame([json.loads(x) for x in fexisting]) if fexisting else pd.DataFrame()
    if not fills_frame.empty:
        fills_frame.to_csv(OUT / "fills.csv", index=False, encoding="utf-8")
        realized = float(fills_frame["realized_pnl_twd"].sum())
    else:
        realized = 0.0
    # unrealized PnL：追蹤進場價 vs 最新參考價
    new_sign = _side_sign(record["side"])
    qty = record["contracts"] * new_sign
    prev_sign = _side_sign(prev.get("side", "FLAT")) if prev else 0
    prev_qty = int(prev.get("contracts", 0)) * prev_sign if prev else 0
    if prev is None or prev_qty == 0 or prev_sign != new_sign:
        entry = float(record.get("fill_price") or record.get("ref_price") or 0)
    else:
        entry = float(prev.get("entry_price") or record.get("fill_price") or record.get("ref_price") or 0)
    mult = float(CFG["multiplier_twd"])
    ref = float(record["ref_price"])
    unrealized = (ref - entry) * qty * mult if qty != 0 else 0.0
    record["entry_price"] = round(entry, 2)
    record["realized_pnl_twd"] = round(realized, 2)
    record["unrealized_pnl_twd"] = round(unrealized, 2)
    record["equity_twd"] = round(float(CFG["capital_twd"]) + realized + unrealized, 2)

    # 2) daily log 依 asof 去重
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

    # 3) equity history 依 asof 去重
    epath = OUT / "equity.jsonl"
    erows = []
    if epath.exists():
        for line in epath.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
                if row.get("asof") != record["asof"]:
                    erows.append(row)
            except Exception:
                continue
    erows.append({"asof": record["asof"], "equity_twd": record["equity_twd"], "realized_pnl_twd": record["realized_pnl_twd"], "unrealized_pnl_twd": record["unrealized_pnl_twd"], "entry_price": record["entry_price"], "capital_twd": CFG["capital_twd"]})
    erows.sort(key=lambda r: r.get("asof", ""))
    epath.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in erows) + "\n", encoding="utf-8")
    pd.DataFrame(erows).to_csv(OUT / "equity.csv", index=False, encoding="utf-8")

    # 4) state
    (OUT / "paper_state.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    if event:
        print("fill event:", json.dumps(event, ensure_ascii=False))
    print(json.dumps(record, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
