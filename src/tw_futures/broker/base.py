"""券商/下單層的共用介面。

`Broker` 抽象了「下單、部位、權益」三件事，讓回測（PaperBroker）與實盤
（ShioajiBroker）可以互換，交易引擎完全不需要知道用的是哪一種。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Dict, Optional

from ..contracts import ContractSpec
from ..models import AccountSnapshot, Fill, Position, Side


class BrokerError(RuntimeError):
    """下單或連線錯誤。"""


class OrderRejected(BrokerError):
    """委託被拒絕或未成交。"""


class Broker(ABC):
    def __init__(self) -> None:
        self._last_prices: Dict[str, float] = {}

    # -- 部位與權益 -------------------------------------------------------
    @property
    @abstractmethod
    def positions(self) -> Dict[str, Position]:
        raise NotImplementedError

    @property
    @abstractmethod
    def equity(self) -> float:
        raise NotImplementedError

    @property
    @abstractmethod
    def margin_used(self) -> float:
        raise NotImplementedError

    @property
    @abstractmethod
    def realized_pnl(self) -> float:
        raise NotImplementedError

    @property
    def initial_equity(self) -> float:
        return 0.0

    # -- 行情標記 ---------------------------------------------------------
    def mark(self, prices: Dict[str, float]) -> None:
        for symbol, price in prices.items():
            try:
                value = float(price)
            except (TypeError, ValueError):
                continue
            if value > 0:
                self._last_prices[symbol] = value

    def last_price(self, symbol: str) -> Optional[float]:
        return self._last_prices.get(symbol)

    def unrealized_pnl(self) -> float:
        total = 0.0
        for symbol, pos in self.positions.items():
            price = self._last_prices.get(symbol)
            if price is None:
                price = pos.avg_price
            total += pos.unrealized_pnl(price)
        return total

    def snapshot(self, ts: datetime) -> AccountSnapshot:
        unrealized = self.unrealized_pnl()
        return AccountSnapshot(
            ts=ts,
            equity=self.equity,
            realized_pnl=self.realized_pnl,
            unrealized_pnl=unrealized,
            margin_used=self.margin_used,
            positions=[p for p in self.positions.values() if p.qty != 0],
        )

    # -- 交易 -------------------------------------------------------------
    @abstractmethod
    def place_market_order(
        self,
        spec: ContractSpec,
        side: Side,
        qty: int,
        ref_price: float,
        ts: Optional[datetime] = None,
        reason: str = "",
        reduce_only: bool = False,
    ) -> Fill:
        raise NotImplementedError

    def close_position(
        self,
        spec: ContractSpec,
        ref_price: float,
        ts: Optional[datetime] = None,
        reason: str = "",
    ) -> Optional[Fill]:
        pos = self.positions.get(spec.underlying)
        if pos is None or pos.qty == 0:
            return None
        side = Side.SELL if pos.qty > 0 else Side.BUY
        return self.place_market_order(
            spec, side, abs(pos.qty), ref_price, ts, reason=reason, reduce_only=True
        )

    def shutdown(self) -> None:  # pragma: no cover - 介面預設
        return None

    # -- 其他 -------------------------------------------------------------
    def describe(self) -> str:
        return self.__class__.__name__
