"""特徵層核心介面（FeatureStore / MarketView）。

目標：把 ATR/RSI/VP 等特徵從 strategy 內移出，讓多策略共用、統一更新、
並可被 quality / dashboard 觀察。第一版只接 ATR。
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, Optional, Protocol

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

    def has(self, name: str) -> bool:
        return self._store.has(name)


class FeatureStore:
    def __init__(self, providers: Optional[Iterable[FeatureProvider]] = None):
        self._providers: Dict[str, FeatureProvider] = {}
        for provider in providers or ():
            self.add(provider)

    def add(self, provider: FeatureProvider) -> None:
        self._providers[provider.name] = provider

    def has(self, name: str) -> bool:
        return name in self._providers

    def update_bar(self, bar: Bar) -> None:
        for provider in self._providers.values():
            provider.update(bar)

    def get(self, name: str, symbol: str) -> Any:
        provider = self._providers.get(name)
        if provider is None:
            return None
        return provider.get(symbol)

    def reset(self) -> None:
        for provider in self._providers.values():
            provider.reset()

    @classmethod
    def from_strategy(cls, strategy: Any) -> "FeatureStore":
        """依 strategy.feature_config() 建立 store；沒有 config 就是空 store。"""
        config = {}
        if hasattr(strategy, "feature_config"):
            config = strategy.feature_config() or {}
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
        return store

    def describe(self) -> Dict[str, str]:
        return {name: type(provider).__name__ for name, provider in self._providers.items()}
