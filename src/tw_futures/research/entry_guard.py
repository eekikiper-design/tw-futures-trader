"""防偽進場（Anti-Fake-Entry）三規則：

1. 雙邊流動性深度檢核：現股 AskSize1 ≥ 目標買進張數 ×3、期貨 BidSize1 ≥ 目標放空口數 ×3
2. 排除漲跌停鎖死區間：現股距漲/跌停不足 1.5% 時禁止建倉
3. 強制滑價懲罰：期貨端額外扣 1 個 Tick

深度檢核需要 L1 五檔報價（Shioaji tick），缺資料時回傳 False 並附原因。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple


@dataclass(frozen=True)
class EntryGuard:
    depth_multiple: float = 3.0
    limit_band: float = 0.015      # 距漲跌停 1.5% 內不進場
    slip_ticks: int = 1            # 強制額外滑價（期貨端）
    tick_size: float = 1.0
    limit_pct: float = 0.10        # 台灣現股每日漲跌停 10%

    def check_depth(self, ask_size1: float | None, need_buy_lots: float, bid_size1: float | None, need_short_lots: float) -> Tuple[bool, str]:
        if ask_size1 is None or bid_size1 is None:
            return False, "缺少五檔報價（需 Shioaji L1 tick）"
        if ask_size1 < need_buy_lots * self.depth_multiple:
            return False, "現股 Ask1 深度不足 3 倍"
        if bid_size1 < need_short_lots * self.depth_multiple:
            return False, "期貨 Bid1 深度不足 3 倍"
        return True, ""

    def check_limit(self, price: float, limit_up: float | None, limit_down: float | None) -> Tuple[bool, str]:
        if price is None or limit_up is None or limit_down is None:
            return True, ""
        band = self.limit_band * price
        if limit_up - price <= band or price - limit_down <= band:
            return False, "距漲跌停不足 1.5%"
        return True, ""

    def apply_slippage(self, px: float, direction: int) -> float:
        """direction: +1 多(買貴)、-1 空(賣低)。"""
        return px + direction * self.slip_ticks * self.tick_size

    def validate(self, snapshot: dict) -> Tuple[bool, str]:
        ok, why = self.check_depth(
            snapshot.get("ask_size1"), snapshot.get("need_buy_lots"),
            snapshot.get("bid_size1"), snapshot.get("need_short_lots"),
        )
        if not ok:
            return False, why
        ok, why = self.check_limit(snapshot.get("price"), snapshot.get("limit_up"), snapshot.get("limit_down"))
        if not ok:
            return False, why
        return True, ""


def compute_limits(prev_close: float, limit_pct: float = 0.10) -> Tuple[float, float]:
    return round(prev_close * (1 + limit_pct), 2), round(prev_close * (1 - limit_pct), 2)
