#!/usr/bin/env python3
"""Data Steward：每日資料健康檢查（不修改資料）。"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "data_health"


def latest_date(path: Path, col: str = "date") -> str | None:
    if not path.exists():
        return None
    try:
        df = pd.read_csv(path, usecols=[col])
        return str(pd.to_datetime(df[col], errors="coerce").max().date())
    except Exception:
        return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--asof", default=date.today().isoformat())
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    checks = []

    def add(name, status, value, detail=""):
        checks.append({"name": name, "status": status, "value": value, "detail": detail})

    for name, path in [
        ("taiex", ROOT / "data/finmind/market/TAIEX.csv"),
        ("tx_futures", ROOT / "data/taifex/index/TX_rolladj.csv"),
        ("tmf_futures", ROOT / "data/taifex/index/TMF_rolladj.csv"),
        ("liquidity", ROOT / "data/taifex/liquidity_panel.csv"),
        ("leaders", ROOT / "data/asof/asof_leaders_2015_2026.csv"),
    ]:
        d = latest_date(path)
        if d is None:
            add(name, "CRITICAL", None, f"missing or unreadable: {path.relative_to(ROOT)}")
        else:
            lag = (date.fromisoformat(args.asof) - date.fromisoformat(d)).days
            if name == "leaders":
                status = "OK" if lag <= 35 else ("WARN" if lag <= 45 else "CRITICAL")
            else:
                status = "OK" if lag <= 5 else ("WARN" if lag <= 14 else "CRITICAL")
            add(name, status, d, f"lag={lag} days")

    mapping_path = ROOT / "data/taifex/contract_map.csv"
    if mapping_path.exists():
        m = pd.read_csv(mapping_path, dtype=str)
        u = pd.read_csv(ROOT / "data/asof/universe.csv", dtype={"symbol": str})
        mapped = set(m.symbol.astype(str)); universe = set(u.symbol.astype(str))
        missing = len(universe - mapped)
        add("contract_mapping", "OK" if missing <= 30 else "WARN", f"{len(universe)-missing}/{len(universe)}", f"missing={missing}")
    else:
        add("contract_mapping", "CRITICAL", None, "contract_map.csv missing")

    margin_meta = ROOT / "data/margin/latest.json"
    if margin_meta.exists():
        try:
            mm = json.loads(margin_meta.read_text(encoding="utf-8"))
            dstr = str(mm.get("date", ""))
            mdate = datetime.strptime(dstr, "%Y%m%d").date()
            lag = (date.fromisoformat(args.asof) - mdate).days
            status = "OK" if lag <= 90 else ("WARN" if lag <= 180 else "CRITICAL")
            add("stock_margin", status, dstr, f"lag={lag} days (threshold 90/180)")
        except Exception as exc:
            add("stock_margin", "WARN", None, f"cannot parse: {exc}")
    else:
        add("stock_margin", "WARN", None, "data/margin/latest.json missing; run scripts/fetch_margin_rates.py")

    ca_meta = ROOT / "data/contract_adj/latest.json"
    if ca_meta.exists():
        try:
            cm = json.loads(ca_meta.read_text(encoding="utf-8"))
            fetched = datetime.fromisoformat(cm.get("fetched_at", ""))
            lag = (date.fromisoformat(args.asof) - fetched.date()).days
            status = "OK" if lag <= 45 else ("WARN" if lag <= 120 else "CRITICAL")
            add("contract_adj", status, fetched.date().isoformat(), f"lag={lag} days (threshold 45/120); run scripts/fetch_contract_adj.py")
        except Exception as exc:
            add("contract_adj", "WARN", None, f"cannot parse: {exc}")
    else:
        add("contract_adj", "WARN", None, "data/contract_adj/latest.json missing; run scripts/fetch_contract_adj.py")

    ref_meta = ROOT / "data/reference/latest.json"
    if ref_meta.exists():
        try:
            rm = json.loads(ref_meta.read_text(encoding="utf-8"))
            fetched = datetime.fromisoformat(rm.get("fetched_at", ""))
            lag = (date.fromisoformat(args.asof) - fetched.date()).days
            status = "OK" if lag <= 45 else ("WARN" if lag <= 120 else "CRITICAL")
            add("reference_data", status, fetched.date().isoformat(), f"lag={lag} days (threshold 45/120); run scripts/fetch_reference_data.py")
        except Exception as exc:
            add("reference_data", "WARN", None, f"cannot parse: {exc}")
    else:
        add("reference_data", "WARN", None, "data/reference/latest.json missing; run scripts/fetch_reference_data.py")

    env = ROOT / ".env"
    add("env_file", "OK" if env.exists() else "WARN", "present" if env.exists() else "missing", "secret content not read")

    statuses = [c["status"] for c in checks]
    overall = "CRITICAL" if "CRITICAL" in statuses else ("WARN" if "WARN" in statuses else "OK")
    report = {"checked_at": datetime.now().isoformat(timespec="seconds"), "asof": args.asof, "overall": overall, "checks": checks}
    (OUT / f"{args.asof}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "latest.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [f"# Data Health {args.asof}", "", f"Overall: **{overall}**", "", "| Check | Status | Value | Detail |", "|---|---|---|---|"]
    lines += [f"| {c['name']} | {c['status']} | {c['value']} | {c['detail']} |" for c in checks]
    (OUT / f"{args.asof}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0 if overall != "CRITICAL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
