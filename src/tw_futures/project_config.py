"""Phase 2：單一設定入口與跨檔案驗證。

不取代既有 loader；先提供 canonical project config 與 validation。
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

import yaml


class ProjectConfigError(ValueError):
    pass


@dataclass
class ProjectConfig:
    root: Path
    trading: Dict[str, Any]
    portfolio: Dict[str, Any]
    risk: Dict[str, Any]
    paper: Dict[str, Any]

    def as_dict(self) -> Dict[str, Any]:
        return {"schema_version": 1, "trading": self.trading, "portfolio": self.portfolio, "risk": self.risk, "paper": self.paper}


def _load_yaml(path: Path) -> Dict[str, Any]:
    if not path.exists():
        raise ProjectConfigError(f"找不到設定檔：{path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ProjectConfigError(f"設定檔不是 mapping：{path}")
    return data


def _require(mapping: Dict[str, Any], key: str, kind: type, where: str) -> Any:
    if key not in mapping:
        raise ProjectConfigError(f"{where} 缺少 {key}")
    value = mapping[key]
    if not isinstance(value, kind):
        raise ProjectConfigError(f"{where}.{key} 型別錯誤：{type(value).__name__}")
    return value


def validate(project: ProjectConfig) -> List[str]:
    issues: List[str] = []
    trading, portfolio, risk, paper = project.trading, project.portfolio, project.risk, project.paper
    try:
        mode = _require(trading, "mode", str, "trading")
        if mode not in {"backtest", "paper", "live"}:
            issues.append(f"trading.mode 不合法：{mode}")
        _require(trading, "symbols", list, "trading")
        _require(portfolio, "target_portfolio_vol", (int, float), "portfolio")
        _require(portfolio, "markets", dict, "portfolio")
        _require(risk, "max_gross_exposure", (int, float), "risk")
        _require(paper, "market", str, "paper")
    except ProjectConfigError as exc:
        issues.append(str(exc))
    caps = {name: data.get("capital_twd") for name, data in (("portfolio", portfolio), ("risk", risk), ("paper", paper))}
    if len(set(caps.values())) != 1 or None in caps.values():
        issues.append(f"capital_twd 不一致：{caps}")
    for name, data in (("portfolio", portfolio), ("paper", paper)):
        vol = data.get("target_portfolio_vol", data.get("target_vol"))
        if not isinstance(vol, (int, float)) or not 0 < float(vol) < 1:
            issues.append(f"{name} target vol 必須在 (0,1)：{vol}")
    gross = risk.get("max_gross_exposure")
    if isinstance(gross, (int, float)) and gross <= 0:
        issues.append(f"risk.max_gross_exposure 必須 >0：{gross}")
    return issues


def load_project_config(path: str | Path = "config/project.yaml") -> ProjectConfig:
    p = Path(path)
    manifest = _load_yaml(p)
    includes = _require(manifest, "includes", dict, "project")
    root = p.parent
    project = ProjectConfig(
        root=root,
        trading=_load_yaml(root / includes["trading"]),
        portfolio=_load_yaml(root / includes["portfolio"]),
        risk=_load_yaml(root / includes["risk"]),
        paper=_load_yaml(root / includes["paper"]),
    )
    issues = validate(project)
    if issues:
        raise ProjectConfigError("設定驗證失敗：\n- " + "\n- ".join(issues))
    return project


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--path", default="config/project.yaml")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        project = load_project_config(args.path)
    except ProjectConfigError as exc:
        print(exc)
        return 1
    if args.json:
        print(json.dumps(project.as_dict(), ensure_ascii=False, indent=2))
    else:
        print(f"OK: {args.path}")
        print(f"capital_twd={project.risk.get('capital_twd')}")
        print(f"markets={list(project.portfolio.get('markets', {}))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
