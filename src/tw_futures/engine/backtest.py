"""回測引擎。

事件流程（避免偷看未來）：
    bar t 收盤 → 策略產生訊號 → bar t+1 開盤成交
    停損/停利則在每根 K 棒內用 high/low 檢查（同一根同時觸及時，停損優先）。

每個交易日收盤強制平倉（可設定），不留倉過夜。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from ..config import Config
from ..contracts import ContractSpec
from ..data.base import DataError, DataFeed, resample_bars
from ..logger import get_logger
from ..metrics import compute_metrics, format_summary
from ..models import Bar, Position, Side, Signal, TradeRecord
from ..risk.manager import RiskManager
from ..storage import TradeJournal
from ..features import FeatureStore, MarketView
from ..strategy.base import Strategy

log = get_logger("engine.backtest")


@dataclass
class BacktestResult:
    equity_curve: pd.DataFrame
    trades: List[TradeRecord]
    metrics: Dict[str, Any]
    start: date
    end: date
    config_summary: str = ""
    output_dir: Optional[Path] = None

    def summary_text(self) -> str:
        return format_summary(self.metrics)


class BacktestEngine:
    def __init__(
        self,
        config: Config,
        feed: DataFeed,
        strategy: Strategy,
        risk: RiskManager,
        broker,
        journal: Optional[TradeJournal] = None,
    ):
        self.config = config
        self.feed = feed
        self.strategy = strategy
        self.features = FeatureStore.from_strategy(strategy)
        strategy.set_view(MarketView(self.features))
        self.risk = risk
        self.broker = broker
        self.journal = journal
        self._specs: Dict[str, ContractSpec] = {
            s.underlying: ContractSpec.from_symbol_config(s) for s in config.symbols
        }
        self._prev_close: Dict[str, float] = {}
        self._trades: List[TradeRecord] = []

    # ------------------------------------------------------------------
    def run(
        self, start: date, end: date, warmup_start: Optional[date] = None
    ) -> BacktestResult:
        """跑回測。

        `warmup_start` 用於 walk-forward：先餵暖機資料給策略累積指標，
        但在 `start` 之前不交易、不記錄績效。
        """
        data_start = (
            start
            if warmup_start is None or warmup_start >= start
            else warmup_start
        )
        interval = self.config.execution.bar_interval_min
        frames: Dict[str, pd.DataFrame] = {}
        for symbol, spec in self._specs.items():
            try:
                frame = self.feed.load(spec, data_start, end)
            except DataError as exc:
                log.warning("%s 資料讀取失敗，略過：%s", symbol, exc)
                continue
            if frame is None or frame.empty:
                log.warning("%s 沒有資料，略過", symbol)
                continue
            frames[symbol] = resample_bars(frame, interval)
        if not frames:
            raise DataError("所有標的都沒有資料，無法回測")

        timeline = sorted(set().union(*[set(df.index) for df in frames.values()]))
        bars_by_ts: Dict[datetime, Dict[str, Bar]] = {}
        for symbol, frame in frames.items():
            for ts, row in frame.iterrows():
                bars_by_ts.setdefault(ts, {})[symbol] = Bar(
                    symbol=symbol,
                    ts=ts,
                    open=float(row["open"]),
                    high=float(row["high"]),
                    low=float(row["low"]),
                    close=float(row["close"]),
                    volume=float(row["volume"]),
                )

        self.strategy.reset()
        self.features.reset()
        self.risk.reset()
        pending: Dict[str, Signal] = {}
        current_day: Optional[date] = None
        curve_rows: List[Dict[str, Any]] = []
        self._trades = []

        trading_started = False
        for ts in timeline:
            bars = bars_by_ts[ts]

            # 暖機階段：只讓策略看到過去的 bar 以累積指標，不交易也不記錄
            if not trading_started and ts.date() < start:
                for bar in bars.values():
                    self.features.update_bar(bar)
                    self.strategy.on_bar(bar, None)
                self._prev_close.update({sym: b.close for sym, b in bars.items()})
                continue

            if not trading_started:
                trading_started = True
                self.risk.reset()
                current_day = ts.date()
                self.risk.start_day(current_day, self.broker.equity)

            day = ts.date()
            if day != current_day:
                current_day = day
                self.risk.start_day(day, self.broker.equity)
                pending.clear()

            # 1) 到期換月：先平倉、當日不再進場
            self._handle_rollover(bars, ts)

            # 2) 執行前一根 K 棒收盤產生的訊號（本根開盤成交）
            if pending:
                for symbol, signal in list(pending.items()):
                    bar = bars.get(symbol)
                    if bar is not None:
                        self._execute(signal, self._specs[symbol], bar, ts)
                    pending.pop(symbol, None)

            # 3) 停損 / 停利（K 棒內 high/low）
            for symbol, bar in bars.items():
                pos = self.broker.positions.get(symbol)
                if pos is None or pos.qty == 0:
                    continue
                level = self.risk.exit_levels(pos, bar)
                if level is not None:
                    price, reason = level
                    self._close(self._specs[symbol], pos, price, ts, reason)

            # 4) 收盤價標記
            self.broker.mark({symbol: bar.close for symbol, bar in bars.items()})
            equity = self.broker.equity

            # 5) 單日虧損上限
            if self.risk.should_halt(equity):
                log.warning("%s 觸發單日虧損上限，平倉並停止交易", ts)
                self._flatten(bars, ts, "daily_loss_limit")
                pending.clear()

            # 6) 收盤後產生下一根訊號
            if not self.risk.halted:
                self._collect_signals(bars, ts, pending)

            # 7) 收盤前平倉
            if self.config.risk.flatten_at_close and ts.time() >= self.config.risk.session_end:
                self._flatten(bars, ts, "session_close")
                pending.clear()

            snap = self.broker.snapshot(ts)
            curve_rows.append(
                {
                    "ts": ts,
                    "equity": snap.equity,
                    "realized": snap.realized_pnl,
                    "unrealized": snap.unrealized_pnl,
                    "margin_used": snap.margin_used,
                }
            )
            if self.journal is not None:
                self.journal.log_equity(
                    ts, snap.equity, snap.realized_pnl, snap.unrealized_pnl, snap.margin_used
                )
            self._prev_close.update({symbol: bar.close for symbol, bar in bars.items()})

        if not trading_started or not curve_rows:
            raise DataError(f"回測期間 {start} ~ {end} 沒有可用交易資料")

        # 收尾：若還有部位（例如資料在盤中結束），以最後價格平倉
        self._flatten({}, timeline[-1], "backtest_end")

        curve = pd.DataFrame(curve_rows).set_index("ts")
        if not curve.empty:
            curve["drawdown"] = curve["equity"] / curve["equity"].cummax() - 1.0
        initial_equity = getattr(self.broker, "initial_equity", self.config.risk.equity)
        metrics = compute_metrics(curve, self._trades, initial_equity)
        return BacktestResult(
            equity_curve=curve,
            trades=list(self._trades),
            metrics=metrics,
            start=start,
            end=end,
            config_summary=self.config.summary(),
        )

    # ------------------------------------------------------------------
    def _handle_rollover(self, bars: Dict[str, Bar], ts: datetime) -> None:
        for symbol, bar in bars.items():
            spec = self._specs[symbol]
            pos = self.broker.positions.get(symbol)
            if pos is not None and pos.qty != 0 and spec.in_roll_window(
                ts.date(), self.config.risk.rollover_days
            ):
                log.warning("%s 接近最後交易日，換月平倉", symbol)
                self._close(spec, pos, bar.open, ts, "rollover")

    def _collect_signals(
        self, bars: Dict[str, Bar], ts: datetime, pending: Dict[str, Signal]
    ) -> None:
        for symbol, bar in bars.items():
            spec = self._specs[symbol]
            if spec.in_roll_window(ts.date(), self.config.risk.rollover_days):
                continue
            self.features.update_bar(bar)
            signal = self.strategy.on_bar(bar, self.broker.positions.get(symbol))
            if signal is None:
                continue
            pending[symbol] = signal
            if self.journal is not None:
                self.journal.log_decision(
                    ts,
                    symbol,
                    signal.action,
                    True,
                    signal.reason or "strategy_signal",
                    {
                        "stop_distance": signal.stop_distance,
                        "take_profit_distance": signal.take_profit_distance,
                    },
                )

    def _execute(self, signal: Signal, spec: ContractSpec, bar: Bar, ts: datetime) -> None:
        symbol = spec.underlying
        pos = self.broker.positions.get(symbol)

        if signal.action == "exit":
            if pos is not None and pos.qty != 0:
                self._close(spec, pos, bar.open, ts, "strategy_exit")
            return

        if pos is not None and pos.qty != 0:
            return  # 已有部位，不重複進場（v1 不金字塔加碼）

        side = Side.BUY if signal.action == "buy" else Side.SELL
        price = bar.open
        stop_distance = signal.stop_distance
        if stop_distance is None or stop_distance <= 0:
            stop_distance = price * self.config.risk.default_stop_pct

        decision = self.risk.screen_entry(
            spec=spec,
            price=price,
            stop_distance=stop_distance,
            equity=self.broker.equity,
            margin_used=self.broker.margin_used,
            ts=ts,
            reference_price=self._prev_close.get(symbol),
            in_roll_window=spec.in_roll_window(ts.date(), self.config.risk.rollover_days),
        )
        if self.journal is not None:
            self.journal.log_decision(
                ts, symbol, signal.action, decision.approved, decision.reason
            )
        if not decision.approved:
            log.debug("%s 訊號被風控否決：%s", symbol, decision.reason)
            return

        fill = self.broker.place_market_order(
            spec, side, decision.qty, price, ts, reason=signal.reason
        )
        if self.journal is not None:
            self.journal.log_fill(fill)

        position = self.broker.positions.get(symbol)
        if position is not None and position.qty != 0:
            stop, tp = self.risk.stop_levels(
                spec=spec,
                entry_price=fill.price,
                side_is_buy=side is Side.BUY,
                stop_distance=stop_distance,
                take_profit_distance=signal.take_profit_distance,
                stop_price=signal.stop_price,
                take_profit_price=signal.take_profit_price,
            )
            position.stop_price = stop
            position.take_profit_price = tp
            log.info(
                "%s %s %d 口 @ %.2f（停損 %.2f / 停利 %s）",
                symbol,
                side.value,
                decision.qty,
                fill.price,
                stop,
                f"{tp:.2f}" if tp else "無",
            )

    def _close(
        self,
        spec: ContractSpec,
        pos: Position,
        ref_price: float,
        ts: datetime,
        reason: str,
    ) -> Optional[TradeRecord]:
        if pos.qty == 0 or ref_price is None or ref_price <= 0:
            return None

        qty = abs(pos.qty)
        side = Side.SELL if pos.qty > 0 else Side.BUY
        entry_side = Side.BUY if pos.qty > 0 else Side.SELL
        entry_price = pos.avg_price
        entry_ts = pos.opened_ts or ts
        entry_fees = pos.entry_fees + pos.entry_tax

        fill = self.broker.place_market_order(spec, side, qty, ref_price, ts, reason=reason)
        if self.journal is not None:
            self.journal.log_fill(fill)

        direction = 1 if entry_side is Side.BUY else -1
        gross = (fill.price - entry_price) * direction * qty * spec.multiplier

        trade = TradeRecord(
            symbol=spec.underlying,
            side=entry_side,
            qty=qty,
            entry_ts=entry_ts,
            entry_price=entry_price,
            exit_ts=ts,
            exit_price=fill.price,
            multiplier=spec.multiplier,
            fees=entry_fees + fill.fee + fill.tax,
            exit_reason=reason,
        )
        self._trades.append(trade)
        if self.journal is not None:
            self.journal.log_trade(trade)
        log.info(
            "%s 平倉 %d 口 @ %.2f（%s，淨損益 %.0f）",
            spec.underlying,
            qty,
            fill.price,
            reason,
            trade.net_pnl,
        )
        return trade

    def _flatten(self, bars: Dict[str, Bar], ts: datetime, reason: str) -> None:
        for symbol, pos in list(self.broker.positions.items()):
            if pos.qty == 0:
                continue
            bar = bars.get(symbol)
            ref = bar.close if bar is not None else self.broker.last_price(symbol)
            if ref is None or ref <= 0:
                ref = pos.avg_price
            self._close(self._specs[symbol], pos, ref, ts, reason)


def save_backtest_outputs(result: BacktestResult, output_dir: str | Path) -> Dict[str, Path]:
    """把回測結果寫成 CSV / JSON / TXT。"""
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    paths: Dict[str, Path] = {}

    if not result.equity_curve.empty:
        equity_path = directory / "equity_curve.csv"
        result.equity_curve.to_csv(equity_path, encoding="utf-8")
        paths["equity_curve"] = equity_path

    trades_path = directory / "trades.csv"
    rows = [
        {
            "symbol": t.symbol,
            "side": t.side.value,
            "qty": t.qty,
            "entry_ts": t.entry_ts,
            "entry_price": t.entry_price,
            "exit_ts": t.exit_ts,
            "exit_price": t.exit_price,
            "gross_pnl": t.gross_pnl,
            "fees": t.fees,
            "net_pnl": t.net_pnl,
            "exit_reason": t.exit_reason,
            "holding_minutes": t.holding_minutes,
        }
        for t in result.trades
    ]
    pd.DataFrame(rows).to_csv(trades_path, index=False, encoding="utf-8")
    paths["trades"] = trades_path

    metrics_path = directory / "metrics.json"
    metrics_path.write_text(
        json.dumps(result.metrics, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    paths["metrics"] = metrics_path

    summary_path = directory / "summary.txt"
    summary_path.write_text(
        result.config_summary + "\n\n" + result.summary_text(), encoding="utf-8"
    )
    paths["summary"] = summary_path
    return paths
