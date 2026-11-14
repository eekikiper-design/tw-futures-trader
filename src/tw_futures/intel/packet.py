"""每日決策包 builder / writer。"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from ..constants import TAIPEI
from ..research import LeaderSignal, SectorHeat
from .schema import SCHEMA_VERSION, DailyDecisionPacket, validate_packet


class DecisionPacketBuilder:
    def __init__(self, max_hold_days: int = 10, market_regime: str = "unknown"):
        self.max_hold_days = max_hold_days
        self.market_regime = market_regime

    def _sector(self, heat: SectorHeat) -> Dict[str, Any]:
        return {
            "sector": heat.sector_id,
            "name": heat.name,
            "status": heat.status,
            "score": round(float(heat.score), 6),
            "ret20": None if heat.ret20 is None else round(float(heat.ret20), 6),
            "breadth": None if heat.breadth is None else round(float(heat.breadth), 4),
            "coverage": f"{heat.coverage}/{heat.members}",
            "confirmed_inflow": bool(heat.confirmed_inflow),
            "flow_mode": heat.flow_mode,
            "price_score": None if heat.price_score is None else round(float(heat.price_score), 6),
            "institutional_score": None if heat.institutional_score is None else round(float(heat.institutional_score), 6),
            "institutional_flow_20d": None if heat.institutional_flow_20d is None else round(float(heat.institutional_flow_20d), 2),
            "flow_ratio": None if heat.flow_ratio is None else round(float(heat.flow_ratio), 6),
            "leaders": [
                {
                    "symbol": leader.symbol,
                    "name": leader.name,
                    "score": round(float(leader.score), 6),
                    "ret20": round(float(leader.ret20), 6),
                    "above_sma20": bool(leader.above_sma20),
                }
                for leader in heat.leaders
            ],
        }

    def _candidate(self, leader: LeaderSignal, heat: SectorHeat) -> Dict[str, Any]:
        return {
            "symbol": leader.symbol,
            "sector": heat.sector_id,
            "score": round(float(leader.score), 6),
            "reason": (
                f"{heat.name} confirmed inflow ({heat.inflow_days}d), "
                f"leader above SMA20, ret20={leader.ret20:.2%}"
            ),
            "invalidation": "sector score < 0 or close < SMA20",
            "max_hold_days": self.max_hold_days,
        }

    def build(
        self,
        as_of: date,
        heats: Iterable[SectorHeat],
        selected: Iterable[LeaderSignal],
        risk: Dict[str, Any],
        data_cutoff: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        heats = list(heats)
        selected = list(selected)
        by_sector = {heat.sector_id: heat for heat in heats}
        candidates = []
        for leader in selected:
            for heat in heats:
                if leader in heat.leaders and heat.confirmed_inflow:
                    candidates.append(self._candidate(leader, heat))
                    break
        cutoff = data_cutoff or datetime.combine(as_of, time(8, 30), tzinfo=TAIPEI)
        expires = datetime.combine(as_of, time(13, 30), tzinfo=TAIPEI)
        packet = DailyDecisionPacket(
            schema_version=SCHEMA_VERSION,
            as_of=as_of.isoformat(),
            data_cutoff=cutoff.isoformat(),
            expires_at=expires.isoformat(),
            market_regime=self.market_regime,
            sectors=[self._sector(h) for h in heats],
            candidates=candidates,
            risk=risk,
            news_available=False,
            news=[],
        ).to_dict()
        errors = validate_packet(packet)
        if errors:
            raise ValueError("invalid decision packet: " + "; ".join(errors))
        return packet


def write_packet(packet: Dict[str, Any], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    import json

    tmp.write_text(json.dumps(packet, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    return path


def load_packet(path: str | Path) -> Dict[str, Any]:
    import json

    packet = json.loads(Path(path).read_text(encoding="utf-8"))
    errors = validate_packet(packet)
    if errors:
        raise ValueError("invalid decision packet: " + "; ".join(errors))
    return packet
