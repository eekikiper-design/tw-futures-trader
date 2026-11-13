"""每日決策包 schema（intel → execution 的唯一契約）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Dict, List, Optional

SCHEMA_VERSION = 1


@dataclass
class DecisionCandidate:
    symbol: str
    sector: str
    score: float
    reason: str
    invalidation: str
    max_hold_days: int = 10


@dataclass
class SectorSnapshot:
    sector: str
    name: str
    status: str
    score: float
    ret20: Optional[float]
    breadth: Optional[float]
    coverage: str
    confirmed_inflow: bool
    leaders: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class DailyDecisionPacket:
    schema_version: int
    as_of: str
    data_cutoff: str
    expires_at: str
    market_regime: str
    sectors: List[Dict[str, Any]]
    candidates: List[Dict[str, Any]]
    risk: Dict[str, Any]
    news_available: bool = False
    news: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "as_of": self.as_of,
            "data_cutoff": self.data_cutoff,
            "expires_at": self.expires_at,
            "market_regime": self.market_regime,
            "news_available": self.news_available,
            "news": self.news,
            "sectors": self.sectors,
            "candidates": self.candidates,
            "risk": self.risk,
        }


def validate_packet(packet: Dict[str, Any], now: Optional[datetime] = None) -> List[str]:
    errors: List[str] = []
    required = ("schema_version", "as_of", "data_cutoff", "expires_at", "sectors", "candidates", "risk")
    for key in required:
        if key not in packet:
            errors.append(f"missing {key}")
    if packet.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"unsupported schema_version {packet.get('schema_version')}")
    try:
        expires = datetime.fromisoformat(packet["expires_at"])
        if now is not None and expires < now:
            errors.append("packet expired")
    except (KeyError, TypeError, ValueError):
        errors.append("invalid expires_at")
    if not isinstance(packet.get("sectors"), list):
        errors.append("sectors must be list")
    if not isinstance(packet.get("candidates"), list):
        errors.append("candidates must be list")
    for candidate in packet.get("candidates") or []:
        if candidate.get("symbol") not in {s.get("symbol") for s in (packet.get("sectors") or []) for s in s.get("leaders", [])}:
            errors.append(f"candidate {candidate.get('symbol')} not in any leader list")
    return errors
