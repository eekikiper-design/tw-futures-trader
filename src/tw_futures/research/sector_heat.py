"""板塊熱力 / 龍頭選擇（研究層）。

「資金流」是 proxy：
- 價格動能（5/20 日）
- 成交量動能（5 日 vs 20 日）
- 廣度（站上 SMA20 的比例）
- 相對大盤強弱

不是三大法人買賣超，也不是保證的資金流。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

import numpy as np
import pandas as pd
import yaml


@dataclass(frozen=True)
class SectorMember:
    symbol: str
    name: str = ""


@dataclass(frozen=True)
class SectorConfig:
    sector_id: str
    name: str
    leaders: List[str] = field(default_factory=list)
    members: List[SectorMember] = field(default_factory=list)
    twse_index: str = ""

    @property
    def symbols(self) -> List[str]:
        return [m.symbol for m in self.members]


@dataclass
class LeaderSignal:
    symbol: str
    name: str
    ret20: float
    volume_ratio: float
    above_sma20: bool
    score: float


@dataclass
class SectorHeat:
    sector_id: str
    name: str
    as_of: date
    status: str  # inflow / neutral / outflow / insufficient
    score: float
    ret5: Optional[float]
    ret20: Optional[float]
    volume_ratio: Optional[float]
    breadth: Optional[float]
    relative_strength: Optional[float]
    coverage: int
    members: int
    inflow_days: int = 0
    confirmed_inflow: bool = False
    leaders: List[LeaderSignal] = field(default_factory=list)
    flow_mode: str = "price_volume"
    price_score: Optional[float] = None
    institutional_score: Optional[float] = None
    institutional_flow_20d: Optional[float] = None
    flow_ratio: Optional[float] = None


class SectorRegistry:
    def __init__(self, sectors: Sequence[SectorConfig]):
        self.sectors = list(sectors)
        self._by_id = {s.sector_id: s for s in sectors}

    @classmethod
    def load(cls, path: str | Path) -> "SectorRegistry":
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        sectors = []
        for sector_id, item in (raw.get("sectors") or {}).items():
            members = [
                SectorMember(symbol=str(m["symbol"]), name=str(m.get("name") or ""))
                for m in item.get("members") or []
            ]
            if not members:
                raise ValueError(f"sector {sector_id} 沒有 members")
            leaders = [str(x) for x in item.get("leaders") or []]
            unknown = [x for x in leaders if x not in {m.symbol for m in members}]
            if unknown:
                raise ValueError(f"sector {sector_id} leaders 不在 members：{unknown}")
            sectors.append(
                SectorConfig(
                    sector_id=str(sector_id),
                    name=str(item.get("name") or sector_id),
                    leaders=leaders,
                    members=members,
                    twse_index=str(item.get("twse_index") or ""),
                )
            )
        if not sectors:
            raise ValueError("sectors.yaml 沒有 sectors")
        return cls(sectors)

    def get(self, sector_id: str) -> SectorConfig:
        return self._by_id[sector_id]

    def all(self) -> List[SectorConfig]:
        return list(self.sectors)


class SectorHeatMonitor:
    def __init__(
        self,
        registry: SectorRegistry,
        bars: Dict[str, pd.DataFrame],
        market: Optional[pd.Series] = None,
        confirm_days: int = 3,
        institutional: Optional[Any] = None,
        flow_mode: str = "price_volume",
        institutional_lookback: int = 20,
    ):
        if flow_mode not in ("price_volume", "institutional", "blended"):
            raise ValueError("flow_mode 必須是 price_volume / institutional / blended")
        self.registry = registry
        self.bars = bars
        self.market = market
        self.confirm_days = confirm_days
        self.institutional = institutional
        self.flow_mode = flow_mode
        self.institutional_lookback = int(institutional_lookback)

    def _institutional_series(self, sector_id: str) -> Optional[pd.Series]:
        if self.institutional is None:
            return None
        if isinstance(self.institutional, pd.DataFrame):
            if sector_id not in self.institutional.columns:
                return None
            series = self.institutional[sector_id]
        else:
            series = self.institutional.get(sector_id) if hasattr(self.institutional, "get") else None
        if series is None or len(series) == 0:
            return None
        series = pd.Series(series).sort_index()
        return series

    @staticmethod
    def _slice(frame: pd.DataFrame, as_of: date) -> pd.DataFrame:
        if frame.empty:
            return frame
        idx = pd.to_datetime(frame.index)
        frame = frame.copy()
        frame.index = idx
        cutoff = pd.Timestamp(as_of)
        if idx.tz is not None and cutoff.tzinfo is None:
            cutoff = cutoff.tz_localize(idx.tz)
        elif idx.tz is None and cutoff.tzinfo is not None:
            cutoff = cutoff.tz_convert(None)
        return frame.loc[:cutoff]

    def _snapshot(self, sector: SectorConfig, as_of: date) -> SectorHeat:
        closes = {}
        volumes = {}
        for member in sector.members:
            frame = self.bars.get(member.symbol)
            if frame is None or frame.empty:
                continue
            frame = self._slice(frame, as_of)
            if len(frame) < 21:
                continue
            closes[member.symbol] = frame["close"].astype(float)
            volumes[member.symbol] = frame["volume"].astype(float)
        if len(closes) < 2:
            return SectorHeat(
                sector_id=sector.sector_id, name=sector.name, as_of=as_of,
                status="insufficient", score=0.0, ret5=None, ret20=None,
                volume_ratio=None, breadth=None, relative_strength=None,
                coverage=len(closes), members=len(sector.members),
            )
        close_frame = pd.DataFrame(closes).dropna()
        volume_frame = pd.DataFrame(volumes).reindex(close_frame.index).fillna(0.0)
        if len(close_frame) < 21:
            return SectorHeat(
                sector_id=sector.sector_id, name=sector.name, as_of=as_of,
                status="insufficient", score=0.0, ret5=None, ret20=None,
                volume_ratio=None, breadth=None, relative_strength=None,
                coverage=len(closes), members=len(sector.members),
            )
        last = close_frame.iloc[-1]
        ret5 = float((last / close_frame.iloc[-6] - 1.0).mean())
        ret20 = float((last / close_frame.iloc[-21] - 1.0).mean())
        vol5 = volume_frame.tail(5).mean()
        vol20 = volume_frame.iloc[-25:-5].mean()
        volume_ratio = float((vol5.replace(0, np.nan) / vol20.replace(0, np.nan)).dropna().mean())
        if not np.isfinite(volume_ratio) or volume_ratio <= 0:
            volume_ratio = 1.0
        breadth = float((last > close_frame.tail(20).mean()).mean())
        market_ret20 = None
        if self.market is not None and not self.market.empty:
            market_series = self._slice(pd.DataFrame({"close": self.market}), as_of)["close"].astype(float)
            if len(market_series) >= 21:
                market_ret20 = float(market_series.iloc[-1] / market_series.iloc[-21] - 1.0)
        relative_strength = ret20 - market_ret20 if market_ret20 is not None else None

        ret_component = float(np.tanh(ret20 / 0.10))
        vol_component = float(np.tanh((volume_ratio - 1.0) / 0.5))
        breadth_component = 2.0 * breadth - 1.0
        rs_component = float(np.tanh((relative_strength or 0.0) / 0.05))
        price_score = 0.4 * ret_component + 0.25 * vol_component + 0.2 * breadth_component + 0.15 * rs_component

        institutional_score = None
        institutional_flow_20d = None
        flow_ratio = None
        inst_series = self._institutional_series(sector.sector_id)
        if inst_series is not None:
            inst_series = inst_series.loc[: pd.Timestamp(as_of)]
            window = inst_series.tail(self.institutional_lookback)
            if len(window) >= max(5, self.institutional_lookback // 2):
                institutional_flow_20d = float(window.sum())
                turnover = (close_frame * volume_frame).sum(axis=1).tail(len(window)).sum()
                if turnover > 0:
                    flow_ratio = institutional_flow_20d / turnover
                    institutional_score = float(np.tanh(flow_ratio / 0.05))

        if self.flow_mode == "institutional" and institutional_score is not None:
            score = institutional_score
        elif self.flow_mode == "blended" and institutional_score is not None:
            score = 0.6 * price_score + 0.4 * institutional_score
        else:
            score = price_score

        if self.flow_mode == "institutional" and institutional_score is not None:
            inflow = score >= 0.35 and (institutional_flow_20d or 0.0) > 0
            outflow = score <= -0.35 and (institutional_flow_20d or 0.0) < 0
        elif self.flow_mode == "blended" and institutional_score is not None:
            inflow = score >= 0.35 and ret20 > 0 and (institutional_flow_20d or 0.0) > 0
            outflow = score <= -0.35 and ret20 < 0 and (institutional_flow_20d or 0.0) < 0
        else:
            inflow = score >= 0.35 and ret20 > 0 and breadth >= 0.5
            outflow = score <= -0.35 and ret20 < 0
        status = "inflow" if inflow else "outflow" if outflow else "neutral"

        leaders = []
        for symbol in sector.leaders:
            if symbol not in close_frame.columns:
                continue
            series = close_frame[symbol]
            member_ret20 = float(series.iloc[-1] / series.iloc[-21] - 1.0)
            member_vol = volume_frame[symbol]
            v5 = float(member_vol.tail(5).mean())
            v20 = float(member_vol.iloc[-25:-5].mean()) if len(member_vol) >= 25 else v5
            vr = v5 / v20 if v20 > 0 else 1.0
            above = bool(series.iloc[-1] > series.tail(20).mean())
            leader_score = 0.7 * member_ret20 + 0.3 * (vr - 1.0)
            leaders.append(
                LeaderSignal(
                    symbol=symbol,
                    name=next((m.name for m in sector.members if m.symbol == symbol), ""),
                    ret20=member_ret20,
                    volume_ratio=vr,
                    above_sma20=above,
                    score=leader_score,
                )
            )
        leaders.sort(key=lambda x: x.score, reverse=True)
        return SectorHeat(
            sector_id=sector.sector_id,
            name=sector.name,
            as_of=as_of,
            status=status,
            score=score,
            ret5=ret5,
            ret20=ret20,
            volume_ratio=volume_ratio,
            breadth=breadth,
            relative_strength=relative_strength,
            coverage=len(closes),
            members=len(sector.members),
            leaders=leaders,
            flow_mode=self.flow_mode,
            price_score=price_score,
            institutional_score=institutional_score,
            institutional_flow_20d=institutional_flow_20d,
            flow_ratio=flow_ratio,
        )

    def compute(self, as_of: date) -> List[SectorHeat]:
        results = []
        for sector in self.registry.all():
            current = self._snapshot(sector, as_of)
            if current.status == "insufficient":
                results.append(current)
                continue
            # 連續 inflow 天數：往前逐日確認，避免用未來資料
            prior_dates = sorted({
                d.date() for frame in self.bars.values() if not frame.empty
                for d in pd.to_datetime(frame.index) if d.date() <= as_of
            })[-self.confirm_days:]
            statuses = []
            for day in prior_dates:
                statuses.append(self._snapshot(sector, day).status)
            current.inflow_days = sum(1 for s in statuses if s == "inflow")
            current.confirmed_inflow = (
                current.status == "inflow"
                and len(statuses) >= self.confirm_days
                and all(s == "inflow" for s in statuses)
            )
            results.append(current)
        return sorted(results, key=lambda x: x.score, reverse=True)


class SectorRotationPolicy:
    """只是一個選股 policy，不是下單引擎。"""

    def __init__(self, max_total: int = 3, max_per_sector: int = 1):
        self.max_total = max_total
        self.max_per_sector = max_per_sector

    def select(self, heats: Iterable[SectorHeat], market_regime: str = "risk_on") -> List[LeaderSignal]:
        if market_regime == "risk_off":
            return []
        selected: List[LeaderSignal] = []
        seen = set()
        for heat in heats:
            if not heat.confirmed_inflow:
                continue
            chosen = 0
            for leader in heat.leaders:
                if chosen >= self.max_per_sector or len(selected) >= self.max_total:
                    break
                if leader.symbol in seen or not leader.above_sma20 or leader.ret20 <= 0:
                    continue
                selected.append(leader)
                seen.add(leader.symbol)
                chosen += 1
        return selected
