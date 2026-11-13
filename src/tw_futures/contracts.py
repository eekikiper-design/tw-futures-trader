"""契約規格：把設定檔的 symbol 轉成可計算損益/保證金/ticks 的物件。"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Optional

from .config import SymbolConfig
from .constants import (
    DEFAULT_MARGIN_RATE,
    MAINTENANCE_TO_INITIAL,
    TAIFEX_CLEARING_FEE,
    TAIFEX_DELIVERY_FEE,
    TAIFEX_EXCHANGE_FEE,
    aggressive_price,
    round_to_tick,
    tick_size,
)


@dataclass(frozen=True)
class ContractSpec:
    """單一股票期貨契約的規格。

    multiplier 以「股數」為單位：一般股票期貨 2,000、小型 100。
    損益 = 價差 × multiplier × 口數。
    """

    underlying: str
    product: Optional[str] = None
    name: str = ""
    multiplier: float = 2000.0
    margin_rate: float = DEFAULT_MARGIN_RATE
    tick: Optional[float] = None
    last_trading_date: Optional[date] = None
    instrument: str = "stock"
    base_price: Optional[float] = None
    supports_night_session: bool = False
    delivery_month: Optional[str] = None

    # -- 由設定檔建立 -----------------------------------------------------
    @classmethod
    def from_symbol_config(cls, cfg: SymbolConfig) -> "ContractSpec":
        return cls(
            underlying=cfg.underlying,
            product=cfg.product,
            name=cfg.name or cfg.underlying,
            multiplier=cfg.multiplier,
            margin_rate=cfg.margin_rate,
            tick=cfg.tick,
            last_trading_date=cfg.last_trading_date,
            instrument=cfg.instrument,
            base_price=cfg.base_price,
            supports_night_session=cfg.supports_night_session,
        )

    def with_product(self, product: Optional[str], **changes) -> "ContractSpec":
        return replace(self, product=product or self.product, **changes)

    # -- 價格規則 ---------------------------------------------------------
    def tick_for(self, price: float) -> float:
        if self.tick:
            return float(self.tick)
        return tick_size(float(price), self.instrument)

    def round_price(self, price: float) -> float:
        return round_to_tick(price, self.tick_for(price))

    def marketable_price(self, price: float, is_buy: bool) -> float:
        return aggressive_price(price, is_buy, self.tick_for(price))

    # -- 損益與保證金 -----------------------------------------------------
    def contract_value(self, price: float) -> float:
        return float(price) * self.multiplier

    def initial_margin(self, price: float) -> float:
        return self.contract_value(price) * self.margin_rate

    def maintenance_margin(self, price: float) -> float:
        return self.initial_margin(price) * MAINTENANCE_TO_INITIAL

    def pnl(self, entry_price: float, exit_price: float, qty: int) -> float:
        return (float(exit_price) - float(entry_price)) * self.multiplier * qty

    # -- 成本 -------------------------------------------------------------
    def exchange_fee(self, qty: int = 1) -> float:
        return (TAIFEX_EXCHANGE_FEE + TAIFEX_CLEARING_FEE + TAIFEX_DELIVERY_FEE) * qty

    # -- 到期 / 換月 ------------------------------------------------------
    def days_to_expiry(self, today: date) -> Optional[int]:
        if self.last_trading_date is None:
            return None
        return (self.last_trading_date - today).days

    def in_roll_window(self, today: date, days: int = 2) -> bool:
        """是否進入換月窗口（到期前 N 天）。

        注意：若使用連續月 R1 的歷史資料，`last_trading_date` 會停在某個月份；
        到期日之後（left < 0）視為「資料已換月」，不再阻擋交易，
        但回測結果會是連續月近似值。
        """
        left = self.days_to_expiry(today)
        if left is None or left < 0:
            return False
        return left <= int(days)

    def expired(self, today: date) -> bool:
        return self.last_trading_date is not None and today > self.last_trading_date
