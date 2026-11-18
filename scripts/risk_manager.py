#!/usr/bin/env python3
"""Risk Manager：paper/研究風控檢查（只讀，不下單）。"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import yaml
from dotenv import load_dotenv
from tw_futures.notify import Notifier

load_dotenv(".env")

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "risk"
CFG = yaml.safe_load((ROOT / "config/risk_limits.yaml").read_text(encoding="utf-8"))


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--notify", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    data_health = load_json(ROOT / "reports/data_health/latest.json")
    paper = load_json(ROOT / "reports/paper/paper_state.json")
    small = load_json(ROOT / "reports/paper/small_capital_state.json")
    checks = []

    def add(name, status, value, detail=""):
        checks.append({"name": name, "status": status, "value": value, "detail": detail})

    add("data_health", data_health.get("overall", "MISSING"), data_health.get("overall"), "reports/data_health/latest.json")
    mode = paper.get("mode") or small.get("mode")
    add("mode", "OK" if mode == "PAPER_ONLY_NOT_SENT" else "BREACH", mode, "must be paper only")
    asof = paper.get("asof") or small.get("asof")
    if asof:
        lag = (date.today() - date.fromisoformat(asof)).days
        add("paper_staleness", "OK" if lag <= CFG["max_paper_staleness_days"] else "WARN", f"{lag}d", f"max {CFG['max_paper_staleness_days']}d")
    else:
        add("paper_staleness", "MISSING", None, "no paper asof")
    notional = float(paper.get("notional_twd") or small.get("notional_twd") or 0)
    gross = notional / CFG["capital_twd"]
    add("gross_exposure", "OK" if gross <= CFG["max_gross_exposure"] else "BREACH", round(gross, 3), f"max {CFG['max_gross_exposure']}")
    we = abs(float(paper.get("weight_error") or small.get("weight_error") or 0))
    add("weight_error", "OK" if we <= CFG["max_weight_error"] else "WARN", round(we, 4), f"max {CFG['max_weight_error']}")
    cn = float(paper.get("contract_notional_twd") or small.get("contract_notional_twd") or 0) / CFG["capital_twd"]
    add("single_contract_notional", "OK" if cn <= CFG["max_contract_notional_pct"] else "WARN", round(cn, 3), f"max {CFG['max_contract_notional_pct']}")
    statuses = [c["status"] for c in checks]
    overall = "BREACH" if "BREACH" in statuses else ("WARN" if "WARN" in statuses else "OK")
    record = {"checked_at": datetime.now().isoformat(timespec="seconds"), "overall": overall, "checks": checks, "paper": paper, "small": small}
    (OUT / "status.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# Risk Manager", "", f"Overall: **{overall}**", "", "| Check | Status | Value | Detail |", "|---|---|---|---|"]
    lines += [f"| {c['name']} | {c['status']} | {c['value']} | {c['detail']} |" for c in checks]
    (OUT / "risk_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if args.notify and overall in ("WARN", "BREACH"):
        detail = "; ".join(f"{c['name']}={c['status']}" for c in checks if c["status"] in ("WARN", "BREACH"))
        text = f"Risk Manager {overall}: {detail}"
        Notifier().warn(text) if overall == "WARN" else Notifier().error(text)
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
