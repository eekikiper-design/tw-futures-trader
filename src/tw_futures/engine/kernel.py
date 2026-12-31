"""ExecutionKernel：backtest/live 共用的下單與平倉核心。

保留兩邊差異：
- 價格來源（backtest bar.open / live ref price）
- 錯誤處理（backtest raise / live _record_error + cooldown）
- 通知與 status（由 callback 注入）

Kernel 只做：
signal(buy/sell) → risk screen → broker order → stop/tp → journal/notify
position → close order → TradeRecord → journal/notify
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable, Optional

from ..config import Config
from ..contracts import ContractSpec
from ..logger import get_logger
from ..models import Fill, Position, Side, Signal, TradeRecord
from ..notify import Notifier
from ..risk.manager import RiskManager
from ..storage import TradeJournal

log = get_logger("engine.kernel")


class ExecutionKernel:
    def __init__(
        self,
        config: Config,
        risk: RiskManager,
        broker: Any,
        journal: Optional[TradeJournal] = None,
        notifier: Optional[Notifier] = None,
        on_error: Optional[Callable[[str], None]] = None,
        on_event: Optional[Callable[[str], None]] = None,
        on_close_error: Optional[Callable[[str], None]] = None,
    ):
        self.config = config
        self.risk = risk
        self.broker = broker
        self.journal = journal
        self.notifier = notifier
        self.on_error = on_error
        self.on_event = on_event
        self.on_close_error = on_close_error

    def _error(self, message: str) -> None:
        if self.on_error is not None:
            self.on_error(message)
        else:
            raise RuntimeError(message)

    def _event(self, message: str) -> None:
        if self.on_event is not None:
            self.on_event(message)

    def execute_signal(
        self,
        signal: Signal,
        spec: ContractSpec,
        ts: datetime,
        price: float,
        position: Optional[Position] = None,
        equity: Optional[float] = None,
        margin_used: Optional[float] = None,
        reference_price: Optional[float] = None,
        in_roll_window: bool = False,
        notify: bool = False,
    ) -> Optional[Fill]:
        """執行 buy/sell signal；exit 由 engine 的 close wrapper 處理。"""
        if signal.action not in ("buy", "sell"):
            return None
        if position is not None and position.qty != 0:
            return None
        if price is None or price <= 0:
            log.warning("%s 沒有有效報價，略過訊號", spec.underlying)
            return None

        symbol = spec.underlying
        side = Side.BUY if signal.action == "buy" else Side.SELL
        stop_distance = signal.stop_distance
        if stop_distance is None or stop_distance <= 0:
            stop_distance = price * self.config.risk.default_stop_pct

        decision = self.risk.screen_entry(
            spec=spec,
            price=price,
            stop_distance=stop_distance,
            equity=equity if equity is not None else self.broker.equity,
            margin_used=margin_used if margin_used is not None else self.broker.margin_used,
            ts=ts,
            reference_price=reference_price,
            in_roll_window=in_roll_window,
        )
        if self.journal is not None:
            self.journal.log_decision(ts, symbol, signal.action, decision.approved, decision.reason)
        if not decision.approved:
            log.debug("%s 訊號被風控否決：%s", symbol, decision.reason)
            return None

        try:
            fill = self.broker.place_market_order(
                spec, side, decision.qty, price, ts, reason=signal.reason
            )
        except Exception as exc:  # pragma: no cover - broker 錯誤由 engine 處理
            self._error(f"{symbol} 下單失敗：{exc}")
            return None

        if self.journal is not None:
            self.journal.log_fill(fill)

        current = self.broker.positions.get(symbol)
        if current is not None and current.qty != 0:
            stop, tp = self.risk.stop_levels(
                spec=spec,
                entry_price=fill.price,
                side_is_buy=side is Side.BUY,
                stop_distance=stop_distance,
                take_profit_distance=signal.take_profit_distance,
                stop_price=signal.stop_price,
                take_profit_price=signal.take_profit_price,
            )
            current.stop_price = stop
            current.take_profit_price = tp
            message = (
                f"{symbol} {side.value} {fill.qty} 口 @ {fill.price:.2f}"
                f"（停損 {stop:.2f}）"
            )
            log.info(message)
            if notify and self.notifier is not None:
                self.notifier.trade(message)
            self._event(message)
        return fill

    def close_position(
        self,
        spec: ContractSpec,
        pos: Position,
        ref_price: float,
        ts: datetime,
        reason: str,
        notify: bool = False,
    ) -> Optional[TradeRecord]:
        if pos.qty == 0 or ref_price is None or ref_price <= 0:
            return None

        qty = abs(pos.qty)
        exit_side = Side.SELL if pos.qty > 0 else Side.BUY
        entry_side = Side.BUY if pos.qty > 0 else Side.SELL
        entry_price = pos.avg_price
        entry_ts = pos.opened_ts or ts
        entry_fees = pos.entry_fees + pos.entry_tax

        try:
            fill = self.broker.place_market_order(
                spec, exit_side, qty, ref_price, ts, reason=reason, reduce_only=True
            )
        except Exception as exc:  # pragma: no cover - broker 錯誤由 engine 處理
            self._error(f"{spec.underlying} 平倉失敗（{reason}）：{exc}")
            if self.on_close_error is not None:
                self.on_close_error(spec.underlying)
            return None

        if self.journal is not None:
            self.journal.log_fill(fill)

        if fill.symbol != spec.underlying or not 0 < fill.qty <= qty or fill.side is not exit_side:
            if self.on_close_error is not None:
                self.on_close_error(spec.underlying)
            self._error(f"{spec.underlying} 平倉回報不符，須對帳（{reason}）")
            return None

        trade = TradeRecord(
            symbol=spec.underlying,
            side=entry_side,
            qty=fill.qty,
            entry_ts=entry_ts,
            entry_price=entry_price,
            exit_ts=ts,
            exit_price=fill.price,
            multiplier=spec.multiplier,
            fees=entry_fees * fill.qty / qty + fill.fee + fill.tax,
            exit_reason=reason,
        )
        if self.journal is not None:
            self.journal.log_trade(trade)
        label = "部分平倉" if fill.qty < qty else "平倉"
        message = (
            f"{spec.underlying} {label} {fill.qty}/{qty} 口 @ {fill.price:.2f}"
            f"（{reason}，淨損益 {trade.net_pnl:,.0f}）"
        )
        log.info(message)
        if notify and self.notifier is not None:
            self.notifier.trade(message)
        self._event(message)
        return trade
