"""監控報價源介面 + 選擇器（「看盤 永豐/凱基 二選一」收斂點）。

對應架構三層的「金融商品資訊源（看盤）」：
- start()  → 啟動連線與訂閱（Shioaji 登入 + TXF 訂閱 ／ 未來 KGI）。
- fetch()  → 抓最新報價（TXF bid/ask + TWN + FX）。
- close()  → 關閉連線。

換券商 = 寫 KgiQuoteSource 實作 + config 改 quote_source: kgi，監控主邏輯不動。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from .executable import Book, Contract


@dataclass
class Quote:
    """一筆即時報價（TXF 台指期 + TWN 富台指 + USD/TWD）。"""

    txf_bid: float
    txf_ask: float
    txf_code: str
    twn_sym: Optional[str]
    twn_price: Optional[float]
    twn_mdc: bool            # True = MDC 即時；False = yfinance 回退
    fx_usdtwd: Optional[float]
    ts: str
    txf_contracts: tuple[Contract, ...] = ()
    txf_books: dict[str, Book] = field(default_factory=dict)
    fx_asof: Optional[date] = None


class QuoteSource(ABC):
    """報價源介面。"""

    @abstractmethod
    def start(self) -> None:
        """啟動連線與訂閱。"""

    @abstractmethod
    def fetch(self) -> Quote:
        """抓最新報價。"""

    @abstractmethod
    def close(self) -> None:
        """關閉連線。"""


QUOTE_SOURCE_CHOICES = ("shioaji", "kgi")


def make_quote_source(name: str = "shioaji", **kwargs) -> QuoteSource:
    """依 name 選報價源。

    - shioaji = 永豐（ShioajiMdcQuoteSource，待把 monitor_spread.py 邏輯抽入）。
    - kgi     = 凱基（KgiQuoteSource，未來）。
    """
    if name == "shioaji":
        from .shioaji_quote import ShioajiMdcQuoteSource

        return ShioajiMdcQuoteSource(**kwargs)
    if name == "kgi":
        raise NotImplementedError("KgiQuoteSource 尚未實作（凱基報價源，待接）")
    raise ValueError(f"不支援的報價源：{name}（可選 {QUOTE_SOURCE_CHOICES}）")
