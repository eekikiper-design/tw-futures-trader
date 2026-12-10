"""領域模型（與券商 API 無關的純資料結構）。

設計原則：
- 所有時間為 tz-aware 的 Asia/Taipei。
- 部位數量 `qty` 有號數：正 = 多單，負 = 空單。
- 損益一律以「契約乘數 × 口數」計算：
      股票期貨 1 口 = 2,000 股，損益 = (賣價 - 買價) × 2,000 × 口數。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional


class Side(str, Enum):
    BUY = "buy"
    SELL = "sell"

    @property
    def sign(self) -> int:
        return 1 if self is Side.BUY else -1

    def opposite(self) -> "Side":
        return Side.SELL if self is Side.BUY else Side.BUY


class OrderType(str, Enum):
    MARKET = "market"
    LIMIT = "limit"


class TimeInForce(str, Enum):
    ROD = "ROD"
    IOC = "IOC"
    FOK = "FOK"


class OrderStatus(str, Enum):
    PENDING = "pending"
    SUBMITTED = "submitted"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    TIMEOUT = "timeout"


@dataclass(frozen=True)
class Bar:
    """一根 K 棒。`ts` 為「右標記」時間，代表 (ts - interval, ts] 的區間。"""

    symbol: str
    ts: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0

    def __post_init__(self) -> None:
        if self.high < self.low:
            raise ValueError(f"invalid bar {self.symbol}@{self.ts}: high < low")


@dataclass(frozen=True)
class Tick:
    """即時行情快照（最後成交價 + 最佳買賣價）。"""

    symbol: str
    ts: datetime
    price: float
    volume: float = 0.0
    bid: Optional[float] = None
    ask: Optional[float] = None
    bid_volume: float = 0.0
    ask_volume: float = 0.0


@dataclass(frozen=True)
class PriceLevel:
    price: float
    volume: float = 0.0


@dataclass(frozen=True)
class OrderBook:
    """五檔/多檔買賣盤快照（價格由高到低/低到高排序）。"""

    symbol: str
    ts: datetime
    bids: tuple[PriceLevel, ...] = ()
    asks: tuple[PriceLevel, ...] = ()

    @property
    def best_bid(self) -> Optional[float]:
        return self.bids[0].price if self.bids else None

    @property
    def best_ask(self) -> Optional[float]:
        return self.asks[0].price if self.asks else None

    @property
    def spread(self) -> Optional[float]:
        if self.best_bid is None or self.best_ask is None:
            return None
        return self.best_ask - self.best_bid

    @property
    def mid(self) -> Optional[float]:
        if self.best_bid is None or self.best_ask is None:
            return None
        return (self.best_bid + self.best_ask) / 2.0

    @property
    def bid_depth(self) -> float:
        return sum(level.volume for level in self.bids)

    @property
    def ask_depth(self) -> float:
        return sum(level.volume for level in self.asks)

    @property
    def imbalance(self) -> Optional[float]:
        total = self.bid_depth + self.ask_depth
        if total <= 0:
            return None
        return (self.bid_depth - self.ask_depth) / total

    def as_dict(self) -> Dict[str, Any]:
        return {
            "symbol": self.symbol,
            "ts": self.ts.isoformat(),
            "bids": [{"price": level.price, "volume": level.volume} for level in self.bids],
            "asks": [{"price": level.price, "volume": level.volume} for level in self.asks],
            "best_bid": self.best_bid,
            "best_ask": self.best_ask,
            "spread": self.spread,
            "bid_depth": self.bid_depth,
            "ask_depth": self.ask_depth,
            "imbalance": self.imbalance,
        }


@dataclass
class Signal:
    """策略產生的訊號；由交易引擎在下一個 bar 開盤執行。"""

    symbol: str
    action: str  # "buy" | "sell" | "exit"
    reason: str = ""
    stop_price: Optional[float] = None
    take_profit_price: Optional[float] = None
    # 以「距離」表達停損/停利，讓引擎能依實際成交價重算（較精確）
    stop_distance: Optional[float] = None
    take_profit_distance: Optional[float] = None
    limit_price: Optional[float] = None

    def __post_init__(self) -> None:
        if self.action not in ("buy", "sell", "exit"):
            raise ValueError(f"unknown signal action: {self.action}")


@dataclass
class Order:
    symbol: str
    side: Side
    qty: int
    order_type: OrderType = OrderType.MARKET
    price: Optional[float] = None
    tif: TimeInForce = TimeInForce.IOC
    reason: str = ""
    created_ts: Optional[datetime] = None
    status: OrderStatus = OrderStatus.PENDING
    broker_order_id: Optional[str] = None

    def __post_init__(self) -> None:
        if self.qty <= 0:
            raise ValueError("order qty must be positive")


@dataclass
class Fill:
    symbol: str
    side: Side
    qty: int
    price: float
    ts: datetime
    fee: float = 0.0
    tax: float = 0.0
    reason: str = ""
    order_id: Optional[str] = None

    @property
    def notional(self) -> float:
        return self.price * self.qty


@dataclass
class Position:
    """單一標的的部位。qty 有號數：正多負空。"""

    symbol: str
    qty: int = 0
    avg_price: float = 0.0
    multiplier: float = 1.0
    stop_price: Optional[float] = None
    take_profit_price: Optional[float] = None
    opened_ts: Optional[datetime] = None
    entry_fees: float = 0.0
    entry_tax: float = 0.0

    @property
    def is_long(self) -> bool:
        return self.qty > 0

    @property
    def is_short(self) -> bool:
        return self.qty < 0

    @property
    def is_flat(self) -> bool:
        return self.qty == 0

    @property
    def abs_qty(self) -> int:
        return abs(self.qty)

    def market_value(self, price: float) -> float:
        return price * abs(self.qty) * self.multiplier

    def unrealized_pnl(self, price: float) -> float:
        if self.qty == 0:
            return 0.0
        return (price - self.avg_price) * self.qty * self.multiplier


@dataclass
class TradeRecord:
    """一筆完整來回交易（進場 → 出場）。"""

    symbol: str
    side: Side  # 進場方向
    qty: int
    entry_ts: datetime
    entry_price: float
    exit_ts: datetime
    exit_price: float
    multiplier: float = 1.0
    fees: float = 0.0
    exit_reason: str = ""

    @property
    def gross_pnl(self) -> float:
        sign = 1 if self.side is Side.BUY else -1
        return (self.exit_price - self.entry_price) * sign * self.qty * self.multiplier

    @property
    def net_pnl(self) -> float:
        return self.gross_pnl - self.fees

    @property
    def holding_minutes(self) -> float:
        return (self.exit_ts - self.entry_ts).total_seconds() / 60.0

    @property
    def return_pct(self) -> float:
        cost = self.entry_price * self.qty * self.multiplier
        return self.net_pnl / cost if cost else 0.0


@dataclass
class OrderEvent:
    """統一的委託事件（回測/模擬/實盤共用）。"""

    order: Order
    status: OrderStatus
    message: str = ""
    broker_order_id: Optional[str] = None
    ts: Optional[datetime] = None


@dataclass
class AccountSnapshot:
    """帳戶/部位快照，供風控、對帳與報告使用。"""

    ts: datetime
    equity: float
    realized_pnl: float = 0.0
    unrealized_pnl: float = 0.0
    margin_used: float = 0.0
    positions: List[Position] = field(default_factory=list)
    available_margin: Optional[float] = None
    initial_margin: Optional[float] = None
    maintenance_margin: Optional[float] = None
    margin_call: Optional[float] = None
    risk_indicator: Optional[float] = None
    source: str = "local"
    stale: bool = False

    @property
    def margin_usage_pct(self) -> float:
        return self.margin_used / self.equity if self.equity else 0.0

    def as_dict(self) -> Dict[str, Any]:
        return {
            "ts": self.ts.isoformat(),
            "equity": round(float(self.equity), 2),
            "realized_pnl": round(float(self.realized_pnl), 2),
            "unrealized_pnl": round(float(self.unrealized_pnl), 2),
            "margin_used": round(float(self.margin_used), 2),
            "available_margin": self.available_margin,
            "initial_margin": self.initial_margin,
            "maintenance_margin": self.maintenance_margin,
            "margin_call": self.margin_call,
            "risk_indicator": self.risk_indicator,
            "source": self.source,
            "stale": self.stale,
            "positions": [
                {
                    "symbol": p.symbol,
                    "qty": p.qty,
                    "avg_price": round(float(p.avg_price), 4),
                }
                for p in self.positions
                if p.qty
            ],
        }
