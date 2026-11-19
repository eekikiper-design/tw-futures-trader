"""期現基差套利「總摩擦成本」模型（已逐項驗證，避免錯估）。

顯性成本（買現貨+空期貨，持有至到期結算，共 4 筆交易）已核對無誤：
- 現貨買/賣手續費 = 名目 × 0.1425% × 折扣
- 現貨賣出證交稅 = 名目 × 0.3%（個股）/ 0.1%（ETF）
- 期貨期交稅 = 名目 × 0.002% × 2 邊
- 期貨手續費 = 每口手續費 × 口數 × 2 邊

隱性滑價（此處採用修正值，非原始文件的統一 0.10%）：
- 個股：0.15%（現股 1 tick 就 0.1%，雙邊吃單 + 期貨 tick）
- ETF：0.05%（0050 1 tick 0.05%，微台指 1 tick 僅 0.0045%）

注意：轉倉省下現貨賣出稅費是「遞延」不是「永久免稅」。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Literal

Instrument = Literal["stock", "etf"]


@dataclass(frozen=True)
class CashCarryCostParams:
    stock_commission_rate: float = 0.001425   # 現貨公定手續費 0.1425%
    commission_discount: float = 0.28         # 電子下單 2.8 折
    stock_sell_tax: float = 0.003             # 一般股票證交稅 0.3%
    etf_sell_tax: float = 0.001               # ETF 證交稅 0.1%
    futures_tax_rate: float = 0.00002         # 期交稅 0.002%／邊
    stock_futures_commission: float = 20.0    # 個股期貨 20 元/口
    micro_futures_commission: float = 10.0    # 微台指 10 元/口
    stock_slippage_pct: float = 0.0015        # 個股滑價（修正值）
    etf_slippage_pct: float = 0.0005          # ETF 滑價（修正值）


def breakdown(notional: float, instrument: Instrument, futures_contracts: int = 1, params: CashCarryCostParams | None = None) -> Dict[str, float]:
    """回傳現貨+期貨四筆交易的完整成本明細（TWD）。"""
    p = params or CashCarryCostParams()
    buy_fee = round(notional * p.stock_commission_rate * p.commission_discount, 2)
    sell_fee = buy_fee
    sell_tax = round(notional * (p.stock_sell_tax if instrument == "stock" else p.etf_sell_tax), 2)
    futures_tax = round(notional * p.futures_tax_rate * 2, 2)
    comm_per = p.stock_futures_commission if instrument == "stock" else p.micro_futures_commission
    futures_commission = round(comm_per * futures_contracts * 2, 2)
    slippage = round(notional * (p.stock_slippage_pct if instrument == "stock" else p.etf_slippage_pct), 2)
    explicit = buy_fee + sell_fee + sell_tax + futures_tax + futures_commission
    total = explicit + slippage
    return {
        "buy_fee": buy_fee, "sell_fee": sell_fee, "sell_tax": sell_tax,
        "futures_tax": futures_tax, "futures_commission": futures_commission,
        "explicit": explicit, "slippage": slippage, "total": total,
        "explicit_pct": round(explicit / notional, 5), "total_pct": round(total / notional, 5),
    }


def breakeven_basis(instrument: Instrument) -> float:
    """損益兩平正價差（用總成本率近似）。"""
    b = breakdown(1_000_000, instrument)
    return b["total_pct"]
