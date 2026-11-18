"""期現套利「保證金現金流錯配」模擬。

模擬放空期貨一腿的每日現金流：現貨帳面獲利與期貨現金虧損隔離，
期貨帳戶淨值低於維持保證金即強制平倉（鎖定實質虧損）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

import pandas as pd


@dataclass(frozen=True)
class MarginSimResult:
    forced_liquidation: bool
    liq_price: Optional[float]
    liq_day: Optional[str]
    max_peak_cash_needed: float      # 持有期間期貨端最深的累計現金缺口（含緩衝）
    final_futures_pnl: float


def simulate_short_futures(
    prices: List[float],
    dates: List[str],
    entry_price: float,
    multiplier: float,
    initial_rate: float = 0.135,
    maintenance_rate: float = 0.1035,
    buffer_rate: float = 0.25,       # 獨立現金緩衝 = 契約價值 25%
) -> MarginSimResult:
    """prices/dates 為進場後逐日「現貨/期貨價格」路徑（近似同步）。"""
    notional = entry_price * multiplier
    margin_deposit = notional * (initial_rate + buffer_rate)  # 原始保證金 + 緩衝
    equity = margin_deposit
    maintenance = notional * maintenance_rate
    peak_needed = 0.0
    for px, d in zip(prices, dates):
        pnl = -(px - entry_price) * multiplier  # 放空：漲則虧
        equity = margin_deposit + pnl
        needed = max(0.0, -pnl) + maintenance - margin_deposit
        peak_needed = max(peak_needed, needed)
        if equity < maintenance:
            return MarginSimResult(
                forced_liquidation=True, liq_price=px, liq_day=d,
                max_peak_cash_needed=peak_needed, final_futures_pnl=pnl,
            )
    return MarginSimResult(
        forced_liquidation=False, liq_price=None, liq_day=None,
        max_peak_cash_needed=peak_needed, final_futures_pnl=pnl,
    )


def path_from_pct(start: float, pct_changes: List[float]) -> List[float]:
    px = start; out = [start]
    for r in pct_changes:
        px *= (1 + r); out.append(px)
    return out
