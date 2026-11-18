"""Phase 3 research pipeline：載入資料、跑 ensemble、輸出 metrics + manifest。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional

import pandas as pd

from tw_futures.data_contracts import ExperimentManifest
from tw_futures.research.reproduce import data_fingerprint, git_commit
from tw_futures.research.trend import (
    TrendConfig,
    ensemble_position,
    load_market_frame,
    performance,
    portfolio_returns,
)


@dataclass
class TrendExperiment:
    name: str
    config: TrendConfig

    def run(self, start: Optional[str] = None, end: Optional[str] = None) -> Dict[str, object]:
        positions: Dict[str, pd.Series] = {}
        returns: Dict[str, pd.Series] = {}
        for market in self.config.markets:
            frame = load_market_frame(Path(self.config.data_dir) / f"{market}_rolladj.csv")
            positions[market] = ensemble_position(frame, self.config.target_vol)
            returns[market] = frame["ret"]
        net = portfolio_returns(positions, returns, self.config.portfolio_vol, self.config.cost_bps)
        if start:
            net = net.loc[start:]
        if end:
            net = net.loc[:end]
        files = [Path(self.config.data_dir) / f"{m}_rolladj.csv" for m in self.config.markets]
        return {"net": net, "positions": positions, "metrics": performance(net), "manifest": self.manifest(git_commit(), data_fingerprint(files))}

    def manifest(self, commit: str = "", fingerprint: str = "") -> ExperimentManifest:
        return ExperimentManifest(
            experiment_id=self.name,
            created_at=datetime.now().astimezone().isoformat(timespec="seconds"),
            git_commit=commit,
            data_version="taifex_index_rolladj_v1",
            data_fingerprint=fingerprint,
            params={
                "markets": self.config.markets,
                "target_vol": self.config.target_vol,
                "portfolio_vol": self.config.portfolio_vol,
                "cost_bps": self.config.cost_bps,
                "components": ["donchian_55_20", "tsmom_63", "tsmom_126", "ma_20_60"],
            },
            costs={"cost_bps": self.config.cost_bps, "roll": "embedded_adjusted"},
            universe=self.config.markets,
            notes="Phase 3 trend ensemble pipeline",
        )


def write_result(result: Dict[str, object], out_dir: str | Path) -> Path:
    path = Path(out_dir); path.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([result["metrics"]]).to_csv(path / "metrics.csv", index=False, encoding="utf-8")
    result["net"].to_csv(path / "returns.csv", encoding="utf-8")
    result["manifest"].write(path / "run.json")
    return path
