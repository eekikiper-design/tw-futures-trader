"""宣告式資料需求與能力 registry。

目的：策略不要直接假設「一定有 5 分 K / tick / 深度」；先宣告需要什麼，
再由 Data Hub / CLI 驗證資料源是否支援。這一層只做 metadata 與驗證，
不改交易行為。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, FrozenSet, Iterable, List, Tuple


class DataKind(str, Enum):
    BARS = "bars"
    TICKS = "ticks"
    QUOTES = "quotes"
    DEPTH = "depth"
    VOLUME = "volume"
    UNDERLYING_BARS = "underlying_bars"
    CROSS_ASSET = "cross_asset"
    CONTRACT_META = "contract_meta"


class Feature(str, Enum):
    ATR = "atr"
    BOLLINGER = "bollinger"
    RSI = "rsi"
    KD = "kd"
    MACD = "macd"
    VWAP = "vwap"
    VOLUME_PROFILE = "volume_profile"
    MARKET_PROFILE = "market_profile"
    PRIOR_DAY_LEVELS = "prior_day_levels"
    OPENING_RANGE = "opening_range"
    CHANNEL = "channel"
    TREND_REGIME = "trend_regime"
    BREADTH = "breadth"
    BASIS = "basis"
    FOOTPRINT = "footprint"
    ORDER_FLOW = "order_flow"
    CORRELATION = "correlation"
    ML_KRONOS = "ml_kronos"
    ML_XGBOOST = "ml_xgboost"


@dataclass(frozen=True)
class DataRequirement:
    data_kinds: FrozenSet[DataKind]
    timeframes: Tuple[int, ...] = (5,)  # 0 = daily
    features: FrozenSet[Feature] = frozenset()
    history_days: int = 365
    warmup_bars: int = 40
    realtime: bool = False

    def to_dict(self) -> Dict[str, object]:
        return {
            "data_kinds": sorted(kind.value for kind in self.data_kinds),
            "timeframes": list(self.timeframes),
            "features": sorted(feature.value for feature in self.features),
            "history_days": self.history_days,
            "warmup_bars": self.warmup_bars,
            "realtime": self.realtime,
        }


@dataclass(frozen=True)
class StrategySpec:
    name: str
    family: str
    direction: str
    requirement: DataRequirement
    implemented: bool = True
    notes: str = ""


def _req(
    kinds: Iterable[DataKind],
    features: Iterable[Feature] = (),
    timeframes: Tuple[int, ...] = (5,),
    history_days: int = 365,
    warmup_bars: int = 40,
    realtime: bool = False,
) -> DataRequirement:
    return DataRequirement(
        data_kinds=frozenset(kinds),
        timeframes=timeframes,
        features=frozenset(features),
        history_days=history_days,
        warmup_bars=warmup_bars,
        realtime=realtime,
    )


# 已實作策略
IMPLEMENTED_SPECS: Dict[str, StrategySpec] = {
    "ma_cross": StrategySpec(
        "ma_cross", "trend", "long/short",
        _req([DataKind.BARS, DataKind.VOLUME], [Feature.ATR], (5, 15), 365, 35),
    ),
    "mean_reversion": StrategySpec(
        "mean_reversion", "mean_reversion", "long/short",
        _req([DataKind.BARS, DataKind.VOLUME], [Feature.ATR, Feature.BOLLINGER], (5, 15), 365, 35),
    ),
    "pbd_inspired": StrategySpec(
        "pbd_inspired", "auction", "long/short",
        _req(
            [DataKind.BARS, DataKind.VOLUME],
            [Feature.ATR, Feature.VOLUME_PROFILE, Feature.MARKET_PROFILE],
            (15,), 730, 60,
        ),
    ),
    "market_profile_80": StrategySpec(
        "market_profile_80", "auction", "long/short",
        _req(
            [DataKind.BARS, DataKind.VOLUME],
            [Feature.ATR, Feature.VOLUME_PROFILE, Feature.PRIOR_DAY_LEVELS],
            (5, 30), 365, 80,
        ),
    ),
    "opening_range_breakout": StrategySpec(
        "opening_range_breakout", "breakout", "long/short",
        _req([DataKind.BARS], [Feature.ATR, Feature.OPENING_RANGE], (5,), 365, 30),
    ),
    "range_reversal": StrategySpec(
        "range_reversal", "mean_reversion", "long/short",
        _req(
            [DataKind.BARS],
            [Feature.ATR, Feature.PRIOR_DAY_LEVELS, Feature.OPENING_RANGE],
            (5,), 365, 30,
        ),
    ),
}


# 研究/尚未實作
RESEARCH_SPECS: Dict[str, StrategySpec] = {
    "breakout_channel": StrategySpec(
        "breakout_channel", "breakout", "long/short",
        _req([DataKind.BARS, DataKind.VOLUME], [Feature.ATR, Feature.CHANNEL], (5, 15, 60), 730, 60),
        implemented=False,
    ),
    "rsi_kd_macd": StrategySpec(
        "rsi_kd_macd", "momentum", "long/short",
        _req([DataKind.BARS], [Feature.ATR, Feature.RSI, Feature.KD, Feature.MACD], (5, 15, 30), 365, 60),
        implemented=False,
    ),
    "vwap_volume_profile": StrategySpec(
        "vwap_volume_profile", "order_flow", "long/short",
        _req(
            [DataKind.TICKS, DataKind.QUOTES, DataKind.VOLUME],
            [Feature.VWAP, Feature.VOLUME_PROFILE, Feature.ORDER_FLOW],
            (1, 5), 730, 60, realtime=True,
        ),
        implemented=False,
    ),
    "footprint_order_flow": StrategySpec(
        "footprint_order_flow", "order_flow", "long/short",
        _req(
            [DataKind.TICKS, DataKind.QUOTES, DataKind.DEPTH, DataKind.VOLUME],
            [Feature.FOOTPRINT, Feature.ORDER_FLOW, Feature.VWAP],
            (1, 5), 365, 60, realtime=True,
        ),
        implemented=False,
    ),
    "cash_futures_arbitrage": StrategySpec(
        "cash_futures_arbitrage", "arbitrage", "market_neutral",
        _req(
            [DataKind.BARS, DataKind.UNDERLYING_BARS, DataKind.CONTRACT_META, DataKind.CROSS_ASSET],
            [Feature.BASIS, Feature.CORRELATION], (1, 5), 730, 60, realtime=True,
        ),
        implemented=False,
    ),
    "pairs_trading": StrategySpec(
        "pairs_trading", "stat_arb", "market_neutral",
        _req(
            [DataKind.BARS, DataKind.CROSS_ASSET],
            [Feature.CORRELATION], (5, 15), 730, 120,
        ),
        implemented=False,
    ),
    "multi_timeframe_regime": StrategySpec(
        "multi_timeframe_regime", "regime", "long/short",
        _req(
            [DataKind.BARS],
            [Feature.ATR, Feature.TREND_REGIME, Feature.BREADTH],
            (5, 15, 60, 0), 730, 120,
        ),
        implemented=False,
    ),
    "short_strategy": StrategySpec(
        "short_strategy", "trend", "short",
        _req([DataKind.BARS, DataKind.TICKS], [Feature.ATR, Feature.VWAP], (5, 15), 365, 60),
        implemented=False,
    ),
    "ml_kronos": StrategySpec(
        "ml_kronos", "ml", "long/short",
        _req([DataKind.BARS], [Feature.ML_KRONOS], (1, 5, 15), 1095, 200),
        implemented=False,
    ),
    "ml_xgboost": StrategySpec(
        "ml_xgboost", "ml", "long/short",
        _req([DataKind.BARS], [Feature.ATR, Feature.RSI, Feature.MACD, Feature.ML_XGBOOST], (5, 15), 1095, 200),
        implemented=False,
    ),
}


ALL_SPECS: Dict[str, StrategySpec] = {**IMPLEMENTED_SPECS, **RESEARCH_SPECS}

# 資料源能力（只描述「原始資料」；特徵由 feature layer 提供）
CAPABILITIES: Dict[str, FrozenSet[DataKind]] = {
    "csv": frozenset({DataKind.BARS, DataKind.VOLUME}),
    "synthetic": frozenset({DataKind.BARS, DataKind.VOLUME}),
    "replay": frozenset({DataKind.BARS, DataKind.TICKS, DataKind.QUOTES, DataKind.VOLUME}),
    "shioaji": frozenset(
        {DataKind.BARS, DataKind.TICKS, DataKind.QUOTES, DataKind.VOLUME, DataKind.CONTRACT_META}
    ),
}


@dataclass
class RequirementCheck:
    spec: StrategySpec
    source: str
    missing_kinds: List[DataKind] = field(default_factory=list)
    missing_features: List[Feature] = field(default_factory=list)
    ok: bool = True


def check_requirement(
    spec: StrategySpec,
    source: str,
    implemented_features: Iterable[Feature] = (),
) -> RequirementCheck:
    source = source.lower()
    capabilities = CAPABILITIES.get(source, frozenset())
    missing_kinds = sorted(spec.requirement.data_kinds - capabilities, key=lambda item: item.value)
    implemented = set(implemented_features)
    missing_features = (
        sorted(spec.requirement.features - implemented, key=lambda item: item.value)
        if implemented
        else []
    )
    return RequirementCheck(
        spec=spec,
        source=source,
        missing_kinds=missing_kinds,
        missing_features=missing_features,
        ok=not missing_kinds and not missing_features,
    )


def specs_for_strategy(name: str) -> StrategySpec:
    try:
        return ALL_SPECS[name]
    except KeyError as exc:
        raise KeyError(f"未知策略 spec：{name}") from exc
