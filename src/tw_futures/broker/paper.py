"""模擬券商：本地撮合、本地帳務。

用途：
- 回測：交易引擎把每根 K 棒的成交價餵進來。
- paper 模式：接 Shioaji 即時行情，但成交與帳務完全由本程式模擬，不下真單。

撮合模型（刻意保守）：
- 市價單以 `ref_price` 加減 `slippage_ticks` 成交（買向上、賣向下）。
- 手續費：每口每邊 `fee_per_contract`。
- 期貨交易稅：契約金額 × `tax_rate`（買賣各課一次）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional

from ..config import CostConfig
from ..constants import TAIPEI
from ..contracts import ContractSpec
from ..models import Fill, Position, Side
from .base import Broker
from .ledger import apply_fill


class PaperBroker(Broker):
    def __init__(
        self,
        initial_equity: float,
        costs: CostConfig,
        positions: Optional[Dict[str, Position]] = None,
    ) -> None:
        super().__init__()
        self._initial_equity = float(initial_equity)
        self.costs = costs
        self._positions: Dict[str, Position] = dict(positions or {})
        self._realized_pnl = 0.0
        self._fees_paid = 0.0
        self._taxes_paid = 0.0
        self.fills: List[Fill] = []

    # -- 查詢 -------------------------------------------------------------
    @property
    def initial_equity(self) -> float:
        return self._initial_equity

    @property
    def positions(self) -> Dict[str, Position]:
        return self._positions

    @property
    def realized_pnl(self) -> float:
        return self._realized_pnl

    @property
    def fees_paid(self) -> float:
        return self._fees_paid

    @property
    def taxes_paid(self) -> float:
        return self._taxes_paid

    @property
    def equity(self) -> float:
        return (
            self._initial_equity
            + self._realized_pnl
            - self._fees_paid
            - self._taxes_paid
            + self.unrealized_pnl()
        )

    @property
    def margin_used(self) -> float:
        total = 0.0
        for symbol, pos in self._positions.items():
            if pos.qty == 0:
                continue
            price = self._last_prices.get(symbol, pos.avg_price)
            total += abs(pos.qty) * price * pos.multiplier * self._margin_rate_for(pos)
        return total

    def _margin_rate_for(self, pos: Position) -> float:
        return getattr(pos, "margin_rate", 0.162)

    # -- 下單 -------------------------------------------------------------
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
        if qty <= 0:
            raise ValueError("qty 必須 > 0")
        if ref_price is None or ref_price <= 0:
            raise ValueError(f"{spec.underlying} 成交參考價無效：{ref_price}")

        ts = ts or datetime.now(tz=TAIPEI)
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=TAIPEI)

        tick = spec.tick_for(ref_price)
        slip = tick * float(self.costs.slippage_ticks)
        price = ref_price + (slip if side is Side.BUY else -slip)
        price = spec.round_price(max(price, tick))

        fee = float(self.costs.fee_per_contract) * qty
        tax = float(self.costs.tax_rate) * price * qty * spec.multiplier

        fill = Fill(
            symbol=spec.underlying,
            side=side,
            qty=qty,
            price=price,
            ts=ts,
            fee=fee,
            tax=tax,
            reason=reason,
        )
        self._apply_fill(spec, fill)
        self.fills.append(fill)
        self._last_prices[spec.underlying] = price
        return fill

    def _apply_fill(self, spec: ContractSpec, fill: Fill) -> None:
        self._fees_paid += fill.fee
        self._taxes_paid += fill.tax
        self._realized_pnl += apply_fill(self._positions, spec, fill)

    def reset_daily(self) -> None:
        """保留介面：PaperBroker 沒有跨日帳務，僅供引擎呼叫。"""
        return None
