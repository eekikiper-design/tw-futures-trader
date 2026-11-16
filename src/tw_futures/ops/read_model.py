"""Phase 4：營運 read model。

Dashboard 只讀這份彙總，不直接讀 data/paper/risk/agent 的細節檔案。
"""

from __future__ import annotations

import json
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional


def _load_json(path: Path) -> Dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _git_commit(root: Path) -> str:
    try:
        return subprocess.run(["git", "-C", str(root), "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=2).stdout.strip()
    except Exception:
        return ""


def _latest_findings(root: Path, limit: int = 5) -> List[str]:
    path = root / "docs/research/agent/FINDINGS.md"
    if not path.exists():
        return []
    headings = [line.strip("# ").strip() for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("## ")]
    return headings[-limit:]


def _latest_experiments(root: Path, limit: int = 5) -> List[str]:
    base = root / "reports/agent_research"
    if not base.exists():
        return []
    dirs = [p for p in base.iterdir() if p.is_dir()]
    dirs.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return [p.name for p in dirs[:limit]]


def _overall(data: Dict[str, Any], risk: Dict[str, Any], ops: Dict[str, Any]) -> str:
    data_status = str(data.get("overall", "MISSING")).upper()
    risk_status = str(risk.get("overall", "MISSING")).upper()
    ops_status = str(ops.get("overall", "MISSING")).upper()
    if data_status == "CRITICAL" or risk_status in {"BREACH", "ALERT"} or ops_status == "ALERT":
        return "ALERT"
    if data_status == "WARN" or risk_status == "WARN" or ops_status == "WARN":
        return "WARN"
    return "OK"


def build_read_model(root: str | Path = ".") -> Dict[str, Any]:
    root = Path(root)
    data = _load_json(root / "reports/data_health/latest.json")
    paper = _load_json(root / "reports/paper/paper_state.json")
    risk = _load_json(root / "reports/risk/status.json")
    ops = _load_json(root / "reports/ops/status.json")
    agents = [
        {"name": "Data Steward", "schedule": "weekdays 18:30", "status": "scheduled"},
        {"name": "Paper Signal", "schedule": "weekdays 18:40", "status": "scheduled"},
        {"name": "Ops Monitor", "schedule": "weekdays 18:45", "status": "scheduled"},
        {"name": "Risk Manager", "schedule": "weekdays 18:50", "status": "scheduled"},
        {"name": "Research Agent", "schedule": "Monday 18:00", "status": "scheduled"},
        {"name": "Red Team Reviewer", "schedule": "Monday 19:00", "status": "scheduled"},
    ]
    model = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "git_commit": _git_commit(root),
        "overall": _overall(data, risk, ops),
        "data": {"overall": data.get("overall"), "checks": data.get("checks", [])},
        "paper": {k: paper.get(k) for k in ("asof", "market", "side", "contracts", "target_weight", "actual_weight", "weight_error", "mode", "fill_status")},
        "risk": {"overall": risk.get("overall"), "checks": risk.get("checks", [])},
        "ops": {"overall": ops.get("overall"), "alerts": ops.get("alerts", []), "warnings": ops.get("warnings", [])},
        "agents": agents,
        "research": {"latest_findings": _latest_findings(root), "latest_experiments": _latest_experiments(root)},
    }
    out = root / "reports/ops/read_model.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(model, ensure_ascii=False, indent=2), encoding="utf-8")
    return model
