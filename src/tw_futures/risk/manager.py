"""風險管理：交易系統的「否決層」。

任何策略訊號都必須先經過這裡。策略只能「建議」，風控才能「決定」。
風控包含：
1. 交易時段（含開盤緩衝）與到期換月窗口
2. 單筆風險預算 → 口數
3. 保證金使用上限
4. 單一標的最大口數
5. 單日最大虧損（觸發後當日停止交易並平倉）
6. 漲跌停追價保護
7. 停損 / 停利出場價計算
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time as dt_time, timedelta
from typing import Optional, Tuple

from ..config import RiskConfig
from ..constants import TAIPEI
from ..contracts import ContractSpec
from ..limits import position_limit_contracts
from ..models import AccountSnapshot, Bar, Position


@dataclass
class RiskDecision:
    approved: bool
    qty: int = 0
    reason: str = ""


class RiskManager:
    def __init__(self, config: RiskConfig):
        self.cfg = config
        self._day: Optional[date] = None
        self._day_start_equity: Optional[float] = None
        self._halted = False

    # -- 日內狀態 ---------------------------------------------------------
    @property
    def halted(self) -> bool:
        return self._halted

    def start_day(self, day: date, equity: float) -> None:
        if self._day != day:
            self._day = day
            self._day_start_equity = float(equity)
            self._halted = False

    def reset(self) -> None:
        self._day = None
        self._day_start_equity = None
        self._halted = False

    def should_halt(self, equity: float) -> bool:
        """單日虧損超過上限 → 回傳 True 並鎖定當日交易。"""
        if self._halted:
            return True
        if self._day_start_equity is None or self._day_start_equity <= 0:
            return False
        loss = float(equity) - self._day_start_equity
        if loss <= -self.cfg.max_daily_loss_pct * self._day_start_equity:
            self._halted = True
            return True
        return False

    # -- 時段 -------------------------------------------------------------
    @staticmethod
    def _to_time(ts: datetime) -> dt_time:
        if ts.tzinfo is not None:
            ts = ts.astimezone(TAIPEI)
        return ts.time()

    def in_session(self, ts: datetime) -> bool:
        t = self._to_time(ts)
        return self.cfg.session_start <= t < self.cfg.session_end

    def can_enter(self, ts: datetime) -> bool:
        if self._halted:
            return False
        t = self._to_time(ts)
        entry_start = (
            datetime.combine(date.today(), self.cfg.session_start)
            + timedelta(minutes=self.cfg.session_open_wait_min)
        ).time()
        cutoff = (
            datetime.combine(date.today(), self.cfg.session_end)
            - timedelta(minutes=self.cfg.entry_cutoff_min)
        ).time()
        return entry_start <= t < cutoff

    def after_session(self, ts: datetime) -> bool:
        return self._to_time(ts) >= self.cfg.session_end

    def check_account(self, snapshot: AccountSnapshot) -> tuple[bool, str]:
        """帳戶層級 gate：只阻擋新進場，不平倉。"""
        if snapshot is None:
            return False, "沒有帳戶快照"
        if (
            self.cfg.account_halt_on_margin_call
            and snapshot.margin_call is not None
            and snapshot.margin_call > 0
        ):
            return False, f"margin_call={snapshot.margin_call:,.0f}"
        if (
            self.cfg.account_risk_indicator_halt > 0
            and snapshot.risk_indicator is not None
            and snapshot.risk_indicator < self.cfg.account_risk_indicator_halt
        ):
            return False, (
                f"risk_indicator={snapshot.risk_indicator:.1f}"
                f" < {self.cfg.account_risk_indicator_halt:.1f}"
            )
        if (
            snapshot.available_margin is not None
            and snapshot.available_margin <= self.cfg.account_min_available_margin
        ):
            return False, f"available_margin={snapshot.available_margin:,.0f}"
        if self.cfg.account_block_on_stale and snapshot.stale:
            return False, "account snapshot stale"
        return True, "通過"

    # -- 進場前檢查 -------------------------------------------------------
    def screen_entry(
        self,
        spec: ContractSpec,
        price: float,
        stop_distance: float,
        equity: float,
        margin_used: float,
        ts: datetime,
        reference_price: Optional[float] = None,
        in_roll_window: bool = False,
    ) -> RiskDecision:
        if self._halted:
            return RiskDecision(False, 0, "已觸發單日虧損上限，今日停止交易")
        if not self.can_enter(ts):
            return RiskDecision(False, 0, "不在允許進場時段")
        if in_roll_window:
            return RiskDecision(False, 0, "接近最後交易日，停止新倉")
        if stop_distance is None or stop_distance <= 0:
            return RiskDecision(False, 0, "停損距離無效")
        if price <= 0:
            return RiskDecision(False, 0, "價格無效")

        # 漲跌停追價保護（以昨收/結算價為基準）
        if reference_price and reference_price > 0 and self.cfg.price_limit_pct > 0:
            change = abs(price - reference_price) / reference_price
            if change >= self.cfg.price_limit_pct * 0.98:
                return RiskDecision(False, 0, f"接近漲跌停（{change:.1%}），不追價")

        exchange_limit = position_limit_contracts(spec.underlying, spec.multiplier)
        risk_budget = max(equity, 0.0) * self.cfg.risk_per_trade_pct
        risk_per_contract = stop_distance * spec.multiplier
        qty_by_risk = int(risk_budget // risk_per_contract) if risk_per_contract > 0 else 0

        margin_per_contract = spec.initial_margin(price)
        margin_capacity = max(equity, 0.0) * self.cfg.max_margin_usage_pct - margin_used
        qty_by_margin = (
            int(margin_capacity // margin_per_contract) if margin_per_contract > 0 else 0
        )

        if self.cfg.sizing_mode == "fixed_margin":
            qty_by_fixed = (
                int((max(equity, 0.0) * self.cfg.fixed_margin_pct) // margin_per_contract)
                if margin_per_contract > 0
                else 0
            )
            qty = min(qty_by_fixed, qty_by_margin, self.cfg.max_position_contracts)
            if exchange_limit is not None:
                qty = min(qty, exchange_limit)
            if qty <= 0:
                return RiskDecision(
                    False,
                    0,
                    "口數不足（固定保證金比例或保證金上限不足）"
                    f"：fixed_qty={qty_by_fixed}, margin_qty={qty_by_margin}",
                )
            return RiskDecision(
                True,
                qty,
                f"通過（fixed_margin={self.cfg.fixed_margin_pct:.0%}, qty={qty}）",
            )

        qty = min(qty_by_risk, qty_by_margin, self.cfg.max_position_contracts)
        if exchange_limit is not None:
            qty = min(qty, exchange_limit)
        if qty <= 0:
            return RiskDecision(
                False,
                0,
                "口數不足（風險預算或保證金上限不足）"
                f"：risk_qty={qty_by_risk}, margin_qty={qty_by_margin}",
            )
        return RiskDecision(True, qty, "通過")

    # -- 停損 / 停利 ------------------------------------------------------
    def stop_levels(
        self,
        spec: ContractSpec,
        entry_price: float,
        side_is_buy: bool,
        stop_distance: Optional[float],
        take_profit_distance: Optional[float],
        stop_price: Optional[float] = None,
        take_profit_price: Optional[float] = None,
    ) -> Tuple[float, Optional[float]]:
        """依成交價計算停損/停利價。距離優先，其次才是策略給的絕對價。"""
        if stop_distance is None or stop_distance <= 0:
            stop_distance = entry_price * self.cfg.default_stop_pct
        if side_is_buy:
            stop = entry_price - stop_distance
            tp = None
            if take_profit_distance and take_profit_distance > 0:
                tp = entry_price + take_profit_distance
            elif take_profit_price:
                tp = take_profit_price
        else:
            stop = entry_price + stop_distance
            tp = None
            if take_profit_distance and take_profit_distance > 0:
                tp = entry_price - take_profit_distance
            elif take_profit_price:
                tp = take_profit_price
        stop = spec.round_price(stop)
        tp = spec.round_price(tp) if tp else None
        return stop, tp

    def exit_levels(self, pos: Position, bar: Bar) -> Optional[Tuple[float, str]]:
        """用 K 棒的高低點檢查停損/停利；同一根 K 棒同時觸及時以停損優先（保守）。"""
        if pos.qty == 0:
            return None
        if pos.qty > 0:
            if pos.stop_price is not None:
                if bar.open <= pos.stop_price:
                    return bar.open, "stop_gap"
                if bar.low <= pos.stop_price:
                    return pos.stop_price, "stop"
            if pos.take_profit_price is not None and bar.high >= pos.take_profit_price:
                return pos.take_profit_price, "take_profit"
        else:
            if pos.stop_price is not None:
                if bar.open >= pos.stop_price:
                    return bar.open, "stop_gap"
                if bar.high >= pos.stop_price:
                    return pos.stop_price, "stop"
            if pos.take_profit_price is not None and bar.low <= pos.take_profit_price:
                return pos.take_profit_price, "take_profit"
        return None

    def tick_exit_levels(self, pos: Position, price: float) -> Optional[Tuple[float, str]]:
        """即時 tick 版的停損/停利檢查。"""
        if pos.qty == 0 or price is None or price <= 0:
            return None
        if pos.qty > 0:
            if pos.stop_price is not None and price <= pos.stop_price:
                return price, "stop"
            if pos.take_profit_price is not None and price >= pos.take_profit_price:
                return price, "take_profit"
        else:
            if pos.stop_price is not None and price >= pos.stop_price:
                return price, "stop"
            if pos.take_profit_price is not None and price <= pos.take_profit_price:
                return price, "take_profit"
        return None
