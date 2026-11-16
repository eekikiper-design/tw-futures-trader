#!/usr/bin/env python3
"""Ops Monitor：paper / 資料 / 風控狀態（只讀）。"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "ops"
CFG = yaml.safe_load((ROOT / "config/risk_limits.yaml").read_text(encoding="utf-8"))


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    data_health = {}
    hp = ROOT / "reports/data_health/latest.json"
    if hp.exists():
        data_health = json.loads(hp.read_text(encoding="utf-8"))
    state = {}
    for sp in (ROOT / "reports/paper/paper_state.json", ROOT / "reports/paper/small_capital_state.json"):
        if sp.exists():
            loaded = json.loads(sp.read_text(encoding="utf-8"))
            if not state:
                state = loaded
            elif loaded.get("executable") is not None:
                state["executable"] = loaded["executable"]
    alerts, warnings = [], []
    if data_health.get("overall") == "CRITICAL":
        alerts.append(f"data_health={data_health.get('overall')}")
    elif data_health.get("overall") == "WARN":
        warnings.append(f"data_health={data_health.get('overall')}")
    if not state:
        alerts.append("paper_state_missing")
    else:
        executable = state.get("executable") if state.get("executable") is not None else int(state.get("contracts", 0)) > 0
        if not executable:
            alerts.append("paper_not_executable")
        limit = float(CFG.get("max_weight_error", 0.10))
        if abs(float(state.get("weight_error", 0))) > limit:
            warnings.append(f"paper_weight_error={state.get('weight_error'):+.2%} > {limit:.0%}")
        asof = state.get("asof")
        if asof:
            lag = (date.today() - date.fromisoformat(asof)).days
            if lag > 5:
                warnings.append(f"paper_stale={lag}d")
    overall = "ALERT" if alerts else ("WARN" if warnings else "OK")
    record = {"checked_at": datetime.now().isoformat(timespec="seconds"), "overall": overall, "alerts": alerts, "warnings": warnings, "data_health": data_health.get("overall"), "paper": state}
    (OUT / "status.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# Ops Monitor", "", f"Overall: **{overall}**", "", "## Alerts"]
    lines += [f"- {a}" for a in alerts] if alerts else ["- none"]
    lines += ["", "## Warnings"]
    lines += [f"- {w}" for w in warnings] if warnings else ["- none"]
    lines += ["", "## Paper", f"- asof: {state.get('asof')}", f"- market: {state.get('market')}", f"- side: {state.get('side')}", f"- target_weight: {state.get('target_weight')}", f"- actual_weight: {state.get('actual_weight')}", f"- contracts: {state.get('contracts')}", f"- mode: {state.get('mode')}", "", "## Data", f"- health: {data_health.get('overall')}"]
    (OUT / "daily_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
