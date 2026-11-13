"""特徵層核心介面（FeatureStore / MarketView）。

目標：把 ATR/RSI/VP 等特徵從 strategy 內移出，讓多策略共用、統一更新、
並可被 quality / dashboard 觀察。第一版只接 ATR。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Iterable, Optional, Protocol

from ..constants import TAIPEI
from ..models import Bar


class FeatureProvider(Protocol):
    name: str

    def update(self, bar: Bar) -> None:
        ...

    def get(self, symbol: str) -> Any:
        ...

    def reset(self) -> None:
        ...


class MarketView:
    """策略唯讀視圖：不暴露 feed、DB、UI。"""

    def __init__(self, store: "FeatureStore"):
        self._store = store

    def feature(self, name: str, symbol: str) -> Any:
        return self._store.get(name, symbol)

    def atr(self, symbol: str) -> Optional[float]:
        value = self._store.get("atr", symbol)
        return float(value) if value is not None else None

    def bollinger(self, symbol: str):
        return self._store.get("bollinger", symbol)

    def prior_day_va(self, symbol: str):
        return self._store.get("prior_day_va", symbol)

    def rsi(self, symbol: str) -> Optional[float]:
        value = self._store.get("rsi", symbol)
        return float(value) if value is not None else None

    def kd(self, symbol: str):
        return self._store.get("kd", symbol)

    def macd(self, symbol: str):
        return self._store.get("macd", symbol)

    def weekly_vp(self, symbol: str):
        return self._store.get("weekly_vp", symbol)

    def opening_range(self, symbol: str):
        return self._store.get("opening_range", symbol)

    def has(self, name: str) -> bool:
        return self._store.has(name)


class FeatureStore:
    def __init__(self, providers: Optional[Iterable[FeatureProvider]] = None):
        self._providers: Dict[str, FeatureProvider] = {}
        self._meta: Dict[str, Dict[str, Dict[str, Any]]] = {}
        self._bar_counts: Dict[str, int] = {}
        for provider in providers or ():
            self.add(provider)

    def add(self, provider: FeatureProvider) -> None:
        self._providers[provider.name] = provider

    def has(self, name: str) -> bool:
        return name in self._providers

    def update_bar(self, bar: Bar, now: Optional[datetime] = None) -> None:
        now = now or datetime.now(tz=TAIPEI)
        self._bar_counts[bar.symbol] = self._bar_counts.get(bar.symbol, 0) + 1
        for name, provider in self._providers.items():
            symbol_meta = self._meta.setdefault(name, {}).setdefault(bar.symbol, {})
            try:
                provider.update(bar)
                value = provider.get(bar.symbol)
                symbol_meta.update(
                    {
                        "updates": symbol_meta.get("updates", 0) + 1,
                        "ready": value is not None,
                        "last_bar_ts": bar.ts.isoformat(),
                        "last_update": now.isoformat(),
                        "last_bar_index": self._bar_counts[bar.symbol],
                        "error": None,
                    }
                )
            except Exception as exc:  # 單一 feature 失敗不應拖垮其他 feature
                symbol_meta.update(
                    {
                        "updates": symbol_meta.get("updates", 0) + 1,
                        "ready": False,
                        "last_bar_ts": bar.ts.isoformat(),
                        "last_update": now.isoformat(),
                        "last_bar_index": self._bar_counts[bar.symbol],
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )

    def get(self, name: str, symbol: str) -> Any:
        provider = self._providers.get(name)
        if provider is None:
            return None
        return provider.get(symbol)

    def reset(self) -> None:
        for provider in self._providers.values():
            provider.reset()
        self._meta.clear()
        self._bar_counts.clear()

    @classmethod
    def from_strategy(cls, strategy: Any) -> "FeatureStore":
        """依 strategy.feature_config() 建立 store；沒有 config 就是空 store。"""
        config = {}
        if hasattr(strategy, "feature_config"):
            config = strategy.feature_config() or {}
        return cls.from_config(config)

    @classmethod
    def from_config(cls, config: Dict[str, Any]) -> "FeatureStore":
        """依 feature config 建立 store；供策略與研究腳本共用。"""
        config = config or {}
        store = cls()
        if "atr" in config:
            from .atr import ATRProvider

            params = config.get("atr") or {}
            store.add(ATRProvider(int(params.get("period", 14))))
        if "bollinger" in config:
            from .bollinger import BollingerProvider

            params = config.get("bollinger") or {}
            store.add(
                BollingerProvider(
                    int(params.get("period", 20)),
                    float(params.get("num_std", 2.0)),
                )
            )
        if "prior_day_va" in config:
            from .prior_day import PriorDayVAProvider

            params = config.get("prior_day_va") or {}
            store.add(
                PriorDayVAProvider(
                    float(params.get("value_area_pct", 0.70)),
                    int(params.get("bins", 40)),
                    int(params.get("min_prior_bars", 20)),
                )
            )
        if "weekly_vp" in config:
            from .weekly_vp import WeeklyVPProvider

            params = config.get("weekly_vp") or {}
            store.add(
                WeeklyVPProvider(
                    float(params.get("value_area_pct", 0.70)),
                    int(params.get("bins", 40)),
                    int(params.get("min_week_bars", 20)),
                )
            )
        if "opening_range" in config:
            from .opening_range import OpeningRangeProvider

            params = config.get("opening_range") or {}
            store.add(OpeningRangeProvider(int(params.get("or_minutes", 30))))
        if "rsi" in config:
            from .rsi import RSIProvider

            params = config.get("rsi") or {}
            store.add(RSIProvider(int(params.get("period", 14))))
        if "kd" in config:
            from .kd import KDProvider

            params = config.get("kd") or {}
            store.add(KDProvider(int(params.get("period", 9)), int(params.get("smooth", 3))))
        if "macd" in config:
            from .macd import MACDProvider

            params = config.get("macd") or {}
            store.add(
                MACDProvider(
                    int(params.get("fast", 12)),
                    int(params.get("slow", 26)),
                    int(params.get("signal", 9)),
                )
            )
        return store

    def freshness(
        self,
        symbol: str,
        now: Optional[datetime] = None,
        max_age_sec: float = 30.0,
        max_age_bars: int = 3,
    ) -> Dict[str, Any]:
        now = now or datetime.now(tz=TAIPEI)
        current_bar = self._bar_counts.get(symbol, 0)
        features: Dict[str, Dict[str, Any]] = {}
        critical = False
        for name in self._providers:
            meta = self._meta.get(name, {}).get(symbol)
            if meta is None:
                features[name] = {"status": "missing", "ready": False}
                continue
            status = "ok"
            if meta.get("error"):
                status = "error"
                critical = True
            elif not meta.get("updates"):
                status = "missing"
            elif not meta.get("ready"):
                status = "warming_up"
            else:
                age_sec = max(
                    0.0,
                    (now - datetime.fromisoformat(meta["last_update"])).total_seconds(),
                )
                age_bars = max(0, current_bar - int(meta.get("last_bar_index", current_bar)))
                if age_sec > max_age_sec or age_bars > max_age_bars:
                    status = "stale"
                    critical = True
            features[name] = {
                "status": status,
                "ready": bool(meta.get("ready")),
                "updates": int(meta.get("updates", 0)),
                "last_bar_ts": meta.get("last_bar_ts"),
                "last_update": meta.get("last_update"),
                "error": meta.get("error"),
            }

        if any(item["status"] == "error" for item in features.values()):
            overall = "error"
        elif any(item["status"] == "stale" for item in features.values()):
            overall = "stale"
        elif any(item["status"] == "warming_up" for item in features.values()):
            overall = "warming_up"
        elif any(item["status"] == "missing" for item in features.values()):
            overall = "missing"
        else:
            overall = "ok"
        return {"symbol": symbol, "status": overall, "critical": critical, "features": features}

    def freshness_all(
        self,
        symbols: Optional[Iterable[str]] = None,
        now: Optional[datetime] = None,
        max_age_sec: float = 30.0,
        max_age_bars: int = 3,
    ) -> Dict[str, Any]:
        names = list(symbols) if symbols is not None else list(self._bar_counts)
        items = [
            self.freshness(symbol, now=now, max_age_sec=max_age_sec, max_age_bars=max_age_bars)
            for symbol in names
        ]
        statuses = {item["status"] for item in items}
        critical = any(item["critical"] for item in items)
        if not items:
            overall = "waiting"
        elif any(status == "error" for status in statuses):
            overall = "error"
        elif any(status == "stale" for status in statuses):
            overall = "stale"
        elif any(status == "warming_up" for status in statuses):
            overall = "warming_up"
        elif any(status == "missing" for status in statuses):
            overall = "missing"
        else:
            overall = "ok"
        return {"status": overall, "critical": critical, "symbols": items}

    def describe(self) -> Dict[str, str]:
        return {name: type(provider).__name__ for name, provider in self._providers.items()}
