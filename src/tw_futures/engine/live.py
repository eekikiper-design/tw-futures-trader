"""即時交易引擎（paper / live 共用）。

- paper：接 Shioaji 即時行情，由 PaperBroker 模擬成交（不下真單）。
- live ：接 Shioaji 即時行情，由 ShioajiBroker 送真單（可切模擬/正式環境）。

安全機制：
- KILL_SWITCH 檔案：存在即平倉並停止。
- 單日虧損上限：觸發即平倉、當日不再進場。
- 收盤前強制平倉（不留倉）。
- 所有訊號/決策/成交/損益寫入 SQLite，並可發 Telegram 通知。
"""

from __future__ import annotations

import json
import os
import queue
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..config import Config
from ..constants import TAIPEI
from ..contracts import ContractSpec
from ..data.aggregator import BarAggregator
from ..features import FeatureStore, MarketView
from .kernel import ExecutionKernel
from ..logger import get_logger
from ..models import Bar, Position, Side, Signal, TradeRecord
from ..notify import Notifier
from ..risk.manager import RiskManager
from ..storage import TradeJournal
from ..stream_quality import StreamQualityMonitor
from ..strategy.base import Strategy

log = get_logger("engine.live")


class LiveEngine:
    def __init__(
        self,
        config: Config,
        session,
        strategy: Strategy,
        risk: RiskManager,
        broker,
        journal: Optional[TradeJournal] = None,
        notifier: Optional[Notifier] = None,
        kill_switch_path: str | Path = "KILL_SWITCH",
        status_path: Optional[str | Path] = None,
    ):
        self.config = config
        self.session = session
        self.strategy = strategy
        self.features = FeatureStore.from_strategy(strategy)
        strategy.set_view(MarketView(self.features))
        self.risk = risk
        self.broker = broker
        self.journal = journal
        self.notifier = notifier or Notifier(enabled=False)
        self.kill_switch_path = Path(kill_switch_path)
        self.status_path = Path(status_path) if status_path else None
        self._last_event = "引擎初始化"
        self._started_at = datetime.now(tz=TAIPEI)
        self._last_error: Optional[str] = None
        self._last_error_at: Optional[datetime] = None
        self._error_count = 0
        self.stream_quality = StreamQualityMonitor(
            bar_interval_min=config.execution.bar_interval_min,
            session_start=config.risk.session_start,
            session_end=config.risk.session_end,
            tick_stale_sec=config.data.stream_tick_stale_sec,
            bar_stale_intervals=config.data.stream_bar_stale_intervals,
            halt_after_sec=config.data.stream_halt_after_sec,
            max_gaps=config.data.stream_max_gaps,
            max_duplicates=config.data.stream_max_duplicates,
        )
        self._quality_notified = False
        self._feature_notified = False

        self.specs: Dict[str, ContractSpec] = {}
        self.aggregator = BarAggregator(
            config.execution.bar_interval_min,
            session_start=self.config.risk.session_start,
        )
        self.trades: List[TradeRecord] = []
        self._day = None
        self._running = False
        self._equity_cache: Optional[float] = None
        self._equity_ts = 0.0
        self._last_halt_check = 0.0
        self._last_heartbeat = 0.0
        self._exit_blocked_until: Dict[str, float] = {}
        self._current_tick = None
        self._last_equity_ts = None
        self._account_halted = False
        self._account_reason = ""
        self._account_notified = False
        self._last_account_check = 0.0
        self._last_reconcile = float("-inf")
        self._reconcile_reason = ""
        self.kernel = ExecutionKernel(
            config,
            risk,
            broker,
            journal,
            notifier=self.notifier,
            on_error=self._record_error,
            on_event=lambda message: self._write_status(message),
            on_close_error=lambda symbol: self._exit_blocked_until.__setitem__(
                symbol, time.monotonic() + 10.0
            ),
        )

    # ------------------------------------------------------------------
    def run(self, duration_sec: Optional[int] = None) -> None:
        self._prepare()
        started = time.monotonic()
        self._running = True
        try:
            while self._running:
                if duration_sec and time.monotonic() - started >= duration_sec:
                    self.notifier.info("已達指定執行時間，準備結束")
                    break
                if self._kill_switch_active():
                    self._emergency_stop("偵測到 KILL_SWITCH 檔案")
                    break
                try:
                    tick = self.session.tick_queue.get(timeout=1.0)
                except queue.Empty:
                    self._on_idle()
                    continue
                if tick is None:
                    self.notifier.info("行情來源結束，準備收尾")
                    break
                try:
                    self._handle_tick(tick)
                except Exception as exc:  # pragma: no cover - 執行期保護
                    self._record_error(f"tick 處理失敗：{exc}")
                    log.exception("tick 處理失敗，停止引擎")
                    break
        except KeyboardInterrupt:
            self.notifier.warn("收到 Ctrl+C，準備平倉並結束")
        finally:
            self._shutdown()

    # ------------------------------------------------------------------
    def _prepare(self) -> None:
        self.features.reset()
        for symbol_cfg in self.config.symbols:
            spec = ContractSpec.from_symbol_config(symbol_cfg)
            resolved = self.session.resolve(spec)
            self.specs[resolved.underlying] = resolved
            self.session.subscribe(resolved)

        if hasattr(self.broker, "sync_positions"):
            self.broker.sync_positions(list(self.specs.values()))

        self.risk.reset()
        self._day = None
        if self.journal is not None:
            self.journal.start_run(
                "live" if self.config.mode == "live" else "paper",
                self.config.to_summary_dict(),
            )
        mode = "實盤" if self.config.mode == "live" else "模擬"
        self.notifier.info(
            f"交易引擎啟動（{mode}）：{', '.join(self.specs)}，"
            f"K 線 {self.config.execution.bar_interval_min} 分"
        )
        self._write_status("引擎啟動")

    # ------------------------------------------------------------------
    def _handle_tick(self, tick) -> None:
        self._current_tick = tick
        symbol = tick.symbol
        self.stream_quality.on_tick(tick)
        if self.stream_quality.critical and not self._quality_notified:
            self._quality_notified = True
            self._record_error("即時資料品質 critical，暫停新進場")
        elif not self.stream_quality.critical:
            self._quality_notified = False
        self._feature_notified = False
        self.broker.mark({symbol: tick.price})

        # 1) 完成 K 棒（即使已過收盤，也要把最後一根收完）
        for bar in self.aggregator.add(symbol, tick.ts, tick.price, tick.volume):
            self._handle_bar(bar)

        # 2) 交易時段外：收盤平倉後不再動作
        if not self.risk.in_session(tick.ts):
            if self.risk.after_session(tick.ts):
                self._flatten_all(tick.ts, "session_close")
            return

        # 3) 單日虧損上限（節流查詢權益）
        now = time.monotonic()
        if now - self._last_halt_check >= 5.0:
            self._last_halt_check = now
            if self.risk.should_halt(self._equity()):
                self.notifier.warn("觸發單日虧損上限，平倉並停止今日交易")
                self._flatten_all(tick.ts, "daily_loss_limit")
                return

        # 3.5) 帳戶層級 gate（每 5 秒）
        self._update_account_risk()

        # 4) 停損 / 停利（逐 tick 檢查）
        pos = self.broker.positions.get(symbol)
        if pos is None or pos.qty == 0:
            return
        level = self.risk.tick_exit_levels(pos, tick.price)
        if level is None:
            return
        price, reason = level
        exit_side = Side.SELL if pos.qty > 0 else Side.BUY
        ref = self._ref_price(symbol, exit_side) or price
        self._close_position(self.specs[symbol], pos, ref, tick.ts, reason)

    # ------------------------------------------------------------------
    def _handle_bar(self, bar: Bar) -> None:
        self.stream_quality.on_bar(bar)
        self.features.update_bar(bar)
        day = bar.ts.date()
        if day != self._day:
            self._day = day
            self._equity_cache = None  # 換日重新查詢權益
            self.risk.start_day(day, self._equity())
            self.notifier.info(
                f"新交易日 {day}：起始權益 {self._equity():,.0f}，"
                f"風控上限 單筆 {self.config.risk.risk_per_trade_pct:.1%} / "
                f"單日 {self.config.risk.max_daily_loss_pct:.1%}"
            )

        self.broker.mark({bar.symbol: bar.close})
        if self.risk.halted:
            return

        feature_health = self.features.freshness_all(
            now=datetime.now(tz=TAIPEI),
            max_age_sec=self.config.data.feature_stale_sec,
            max_age_bars=self.config.data.feature_stale_bars,
        )
        features_critical = bool(feature_health.get("critical"))
        if features_critical and not self._feature_notified:
            self._feature_notified = True
            self._record_error("特徵資料 stale/error，阻塞新進場（仍允許出場）")
        elif not features_critical:
            self._feature_notified = False

        position = self.broker.positions.get(bar.symbol)
        if self.stream_quality.critical or features_critical or self._account_halted:
            # 資料不可信：禁止新進場，但仍允許策略「出場」訊號
            if not self._quality_notified:
                self._quality_notified = True
                self._record_error("即時資料品質 critical，阻塞新進場（仍允許出場）")
            if position is not None and position.qty != 0:
                signal = self.strategy.on_bar(bar, position)
                if signal is not None and signal.action == "exit":
                    self._handle_signal(signal, bar)
        else:
            signal = self.strategy.on_bar(bar, position)
            if signal is not None:
                self._handle_signal(signal, bar)

        if (
            self.config.risk.flatten_at_close
            and bar.ts.time() >= self.config.risk.session_end
        ):
            self._flatten_all(bar.ts, "session_close")

        self._write_status()
        if self.journal is not None and bar.ts != self._last_equity_ts:
            self._last_equity_ts = bar.ts
            try:
                equity_now = float(self.broker.equity)
            except Exception:  # pragma: no cover - 防禦性
                equity_now = self._equity()
            self.journal.log_equity(
                bar.ts,
                equity_now,
                self.broker.realized_pnl,
                self.broker.unrealized_pnl(),
                self.broker.margin_used,
            )

    def _handle_signal(self, signal: Signal, bar: Bar) -> None:
        symbol = signal.symbol
        spec = self.specs[symbol]
        pos = self.broker.positions.get(symbol)

        if signal.action == "exit":
            if pos is not None and pos.qty != 0:
                exit_side = Side.SELL if pos.qty > 0 else Side.BUY
                ref = self._ref_price(symbol, exit_side)
                if ref:
                    self._close_position(spec, pos, ref, bar.ts, "strategy_exit")
            return

        self._reconcile_account()
        self._update_account_risk()
        if self._reconcile_reason or self._account_halted:
            return

        pos = self.broker.positions.get(symbol)
        side = Side.BUY if signal.action == "buy" else Side.SELL
        ref = self._ref_price(symbol, side)
        if ref is None or ref <= 0:
            log.warning("%s 沒有有效報價，略過訊號", symbol)
            return
        self.kernel.execute_signal(
            signal,
            spec,
            bar.ts,
            price=ref,
            position=pos,
            equity=self._equity(),
            margin_used=self.broker.margin_used,
            reference_price=self.broker.last_price(symbol),
            in_roll_window=spec.in_roll_window(bar.ts.date(), self.config.risk.rollover_days),
            notify=True,
        )

    # ------------------------------------------------------------------
    def _close_position(
        self, spec: ContractSpec, pos: Position, ref_price: float, ts: datetime, reason: str
    ) -> Optional[TradeRecord]:
        now = time.monotonic()
        if self._exit_blocked_until.get(spec.underlying, 0) > now:
            return None
        trade = self.kernel.close_position(spec, pos, ref_price, ts, reason, notify=True)
        if trade is not None:
            self.trades.append(trade)
        return trade

    def _flatten_all(self, ts: datetime, reason: str) -> None:
        for symbol, pos in list(self.broker.positions.items()):
            if pos.qty == 0:
                continue
            exit_side = Side.SELL if pos.qty > 0 else Side.BUY
            ref = self._ref_price(symbol, exit_side) or self.broker.last_price(symbol)
            if ref is None or ref <= 0:
                ref = pos.avg_price
            if symbol in self.specs:
                self._close_position(self.specs[symbol], pos, ref, ts, reason)

    # ------------------------------------------------------------------
    def _on_idle(self) -> None:
        self._reconcile_account()
        self.stream_quality.evaluate()
        if self.stream_quality.critical and not self._quality_notified:
            self._quality_notified = True
            self._record_error("即時資料品質 critical（心跳檢查）")
        now = time.monotonic()
        if now - self._last_heartbeat >= 30.0:
            self._last_heartbeat = now
            positions = {s: p.qty for s, p in self.broker.positions.items() if p.qty}
            log.info(
                "心跳：權益 %.0f，部位 %s，已實現 %.0f，成交筆數 %d",
                self._equity(),
                positions or "空手",
                self.broker.realized_pnl,
                len(self.trades),
            )
            self._write_status()

        current = datetime.now(tz=TAIPEI)
        if self.risk.after_session(current) and self._has_positions():
            self._flatten_all(current, "session_close")

        if self._kill_switch_active():
            self._emergency_stop("偵測到 KILL_SWITCH 檔案")

    def _emergency_stop(self, reason: str) -> None:
        self.notifier.error(f"緊急停止：{reason}")
        self._write_status(f"緊急停止：{reason}")
        self._flatten_all(datetime.now(tz=TAIPEI), "emergency_stop")
        if self.journal is not None:
            self.journal.log_decision(
                datetime.now(tz=TAIPEI), "*", "emergency_stop", True, reason
            )
        self._running = False

    def _shutdown(self) -> None:
        self._running = False
        # 收掉最後一根還沒完成的 K 棒（最後一個 tick 之後不會再有 tick 觸發）
        for bar in self.aggregator.flush():
            self._handle_bar(bar)
        if self._has_positions():
            self.notifier.warn("引擎結束前仍有部位，執行最後平倉")
            self._flatten_all(datetime.now(tz=TAIPEI), "shutdown")
        try:
            self.broker.shutdown()
        except Exception as exc:  # pragma: no cover
            log.debug("broker shutdown 失敗：%s", exc)
        total = sum(t.net_pnl for t in self.trades)
        self.notifier.info(
            f"引擎已停止：成交 {len(self.trades)} 筆，已實現淨損益 {total:,.0f}"
        )
        self._write_status("引擎已停止")
        if self.journal is not None:
            self.journal.close()

    # ------------------------------------------------------------------
    def _record_error(self, message: str) -> None:
        """集中記錄錯誤：logger + Telegram + status.json（dashboard 會亮紅燈）。"""
        self._error_count += 1
        self.stream_quality.on_error(str(message))
        self._last_error = str(message)
        self._last_error_at = datetime.now(tz=TAIPEI)
        self.notifier.error(self._last_error)
        self._write_status(f"錯誤：{self._last_error}")

    def _write_status(self, event: Optional[str] = None) -> None:
        """把即時狀態寫成 JSON 心跳，供 dashboard / 外部監控讀取。"""
        if self.status_path is None:
            return
        if event:
            self._last_event = event
        now = datetime.now(tz=TAIPEI)
        try:
            # 狀態要即時，這裡直接查（呼叫頻率是每根 bar / 每次成交，不會打爆 API）
            equity = float(self.broker.equity)
        except Exception:  # pragma: no cover - 防禦性
            equity = self._equity_cache or 0.0

        positions: Dict[str, Dict[str, Any]] = {}
        for symbol, pos in self.broker.positions.items():
            if pos.qty == 0:
                continue
            last = self.broker.last_price(symbol)
            positions[symbol] = {
                "qty": pos.qty,
                "avg_price": round(float(pos.avg_price), 4),
                "last_price": round(float(last), 4) if last else None,
                "stop_price": round(float(pos.stop_price), 4) if pos.stop_price else None,
                "take_profit_price": round(float(pos.take_profit_price), 4)
                if pos.take_profit_price
                else None,
            }

        symbols: Dict[str, Dict[str, Any]] = {}
        for symbol, tick in list(self.session.latest.items()):
            symbols[symbol] = {
                "price": tick.price,
                "bid": tick.bid,
                "ask": tick.ask,
                "volume": tick.volume,
                "ts": tick.ts.isoformat(),
            }

        feature_health = self.features.freshness_all(
            now=now,
            max_age_sec=self.config.data.feature_stale_sec,
            max_age_bars=self.config.data.feature_stale_bars,
        )
        account_payload = None
        if hasattr(self.broker, "account_snapshot"):
            try:
                account_payload = self.broker.account_snapshot().as_dict()
            except Exception:  # pragma: no cover - 防禦性
                account_payload = None
        order_health = None
        session = getattr(self, "session", None)
        if session is not None and hasattr(session, "order_health"):
            try:
                order_health = session.order_health()
            except Exception:  # pragma: no cover - 防禦性
                order_health = None
        payload = {
            "ts": now.isoformat(),
            "started_at": self._started_at.isoformat(),
            "mode": self.config.mode,
            "running": self._running,
            "day": self._day.isoformat() if self._day else None,
            "equity": round(float(equity), 2),
            "realized": round(float(self.broker.realized_pnl), 2),
            "unrealized": round(float(self.broker.unrealized_pnl()), 2),
            "margin_used": round(float(self.broker.margin_used), 2),
            "halted": self.risk.halted,
            "trades": len(self.trades),
            "positions": positions,
            "symbols": symbols,
            "last_event": self._last_event,
            "last_error": self._last_error,
            "last_error_at": self._last_error_at.isoformat()
            if self._last_error_at
            else None,
            "error_count": self._error_count,
            "quality": self.stream_quality.snapshot(),
            "features": feature_health,
            "account": account_payload,
            "account_gate": {
                "halted": self._account_halted or bool(self._reconcile_reason),
                "reason": self._account_reason,
                "reconcile_reason": self._reconcile_reason,
            },
            "order_health": order_health,
            "config": self.config.summary(),
            "config_detail": self.config.to_summary_dict(),
        }
        try:
            self.status_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.status_path.with_name(self.status_path.name + ".tmp")
            tmp.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            os.replace(tmp, self.status_path)
        except OSError as exc:  # pragma: no cover - 寫狀態失敗不影響交易
            log.debug("寫入 status.json 失敗：%s", exc)

    def _update_account_risk(self, force: bool = False) -> None:
        """每 5 秒檢查 AccountSnapshot；只擋新進場，不平倉。"""
        if not hasattr(self.broker, "account_snapshot"):
            return
        now = time.monotonic()
        if not force and now - self._last_account_check < 5.0:
            return
        self._last_account_check = now
        try:
            snapshot = self.broker.account_snapshot()
        except Exception as exc:  # pragma: no cover - 防禦性
            self._account_halted = True
            self._account_reason = f"account snapshot 失敗：{exc}"
            if not self._account_notified:
                self._account_notified = True
                self._record_error(self._account_reason)
            return
        ok, reason = self.risk.check_account(snapshot)
        if not ok:
            self._account_halted = True
            self._account_reason = reason
            if not self._account_notified:
                self._account_notified = True
                self._record_error(f"帳戶風控 gate：{reason}（僅阻擋新進場）")
        else:
            if self._account_halted:
                self.notifier.info("帳戶風控 gate 恢復")
            self._account_halted = False
            self._account_reason = ""
            self._account_notified = False

    def _reconcile_account(self) -> None:
        """每 account_reconcile_sec 同步 positions + order health；不平倉。"""
        interval = float(self.config.risk.account_reconcile_sec)
        production = self.config.is_live and not self.config.shioaji_simulation
        if interval <= 0:
            if production:
                self._reconcile_reason = "正式環境不可停用帳務對帳"
            return
        now = time.monotonic()
        if now - self._last_reconcile < interval:
            return
        self._last_reconcile = now
        failures = []
        if hasattr(self.broker, "sync_positions"):
            try:
                self.broker.sync_positions(list(self.specs.values()))
            except Exception:
                failures.append("定期部位對帳失敗")
        elif production:
            failures.append("缺少部位查詢")
        if hasattr(self.session, "reconcile_orders"):
            try:
                result = self.session.reconcile_orders()
                if result.get("ok") is not True or (production and not result.get("health", {}).get("available")):
                    failures.append("定期委託對帳失敗")
            except Exception:
                failures.append("定期委託對帳失敗")
        elif production:
            failures.append("缺少委託查詢")
        self._reconcile_reason = "；".join(failures)
        if failures:
            log.warning("%s；阻擋新倉", self._reconcile_reason)
        self._update_account_risk(force=True)

    def _ref_price(self, symbol: str, side: Side) -> Optional[float]:
        tick = getattr(self, "_current_tick", None)
        if tick is None or tick.symbol != symbol:
            tick = self.session.latest.get(symbol)
        if tick is not None:
            price = tick.ask if side is Side.BUY else tick.bid
            if price and price > 0:
                return float(price)
            if tick.price > 0:
                return float(tick.price)
        return self.broker.last_price(symbol)

    def _equity(self) -> float:
        now = time.monotonic()
        ttl = 0.0 if self.config.mode == "paper" else 10.0
        if self._equity_cache is not None and now - self._equity_ts < ttl:
            return self._equity_cache
        try:
            value = float(self.broker.equity)
        except Exception as exc:  # pragma: no cover
            log.debug("查詢權益失敗：%s", exc)
            value = self._equity_cache or self.config.risk.equity
        self._equity_cache = value
        self._equity_ts = now
        return value

    def _has_positions(self) -> bool:
        return any(p.qty != 0 for p in self.broker.positions.values())

    def _kill_switch_active(self) -> bool:
        return self.kill_switch_path.exists()
