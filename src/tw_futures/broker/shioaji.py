"""Shioaji（永豐金證券）轉接層。

對應 Shioaji Python SDK 1.7.x：
- 登入：`sj.Shioaji(simulation=...)` + `api.login(..., force_refresh=True)`
  （force_refresh 可避開 1.7.6+ 對 signed=False 帳戶的 406 Account Not Acceptable）
- 商品：`api.contracts.get()` / `api.contracts.futures()` / `futures_by_underlying()`
- 行情：`api.subscribe(contract, quote_type=sj.QuoteType.Tick)`
- 下單：`sj.FuturesOrder(...)` + `api.place_order(contract, order)`
- 部位：`api.list_positions(account=api.futopt_account)`
- 保證金：`api.margin(account=api.futopt_account)`

重要：
- `api.kbars()/ticks()` 的 `ts` 已是台灣牆鐘時間，不要再 +8 小時。
- 期交所不接受「市價 + ROD」；本層一律使用「可成交限價 + IOC」。
"""

from __future__ import annotations

import dataclasses
import queue
import time
from collections import deque
from datetime import datetime
from math import isfinite
from typing import Any, Dict, List, Optional

from ..config import Config, ConfigError
from ..constants import TAIPEI
from ..contracts import ContractSpec
from ..execution.order_state import TERMINAL_STATES, OrderState, classify_status
from ..logger import get_logger
from ..models import Fill, OrderBook, Position, PriceLevel, Side, Tick
from ..security import redact_secrets
from .base import Broker, BrokerError, OrderRejected
from .ledger import apply_fill

log = get_logger("broker.shioaji")


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
        return result if result == result else default  # 排除 NaN
    except (TypeError, ValueError):
        return default


def _enum_text(value: Any) -> str:
    text = getattr(value, "value", None)
    if isinstance(text, str):
        return text
    return str(value).split(".")[-1] if value is not None else ""


class ShioajiSession:
    """封裝登入、商品解析、訂閱與即時行情佇列。"""

    def __init__(self, config: Config):
        self.config = config
        self.sj = None
        self.api = None
        self.accounts: List[Any] = []
        self.tick_queue: "queue.Queue[Tick]" = queue.Queue(maxsize=20000)
        self.latest: Dict[str, Tick] = {}
        self._contracts: Dict[str, Any] = {}
        self._resolved_specs: Dict[str, ContractSpec] = {}
        self._code_to_symbol: Dict[str, str] = {}
        self._quotes: Dict[str, Dict[str, float]] = {}
        self._books: Dict[str, OrderBook] = {}
        self._subscribed: set = set()
        self._connected = False
        self.order_events: deque = deque(maxlen=1000)
        self.order_report_subscribed = False
        self._last_order_event: Optional[dict] = None

    # -- 連線 -------------------------------------------------------------
    def connect(self, *, confirm_live: bool = False) -> "ShioajiSession":
        try:
            simulation = self.config.authorize_shioaji(confirm_live=confirm_live)
        except ConfigError as exc:
            raise BrokerError(str(exc)) from exc
        cfg = self.config.shioaji
        if not cfg.api_key or not cfg.secret_key:
            raise BrokerError(
                "缺少 Shioaji 憑證。請複製 .env.example 為 .env，填入 "
                f"{cfg.api_key_env} / {cfg.secret_key_env}。"
            )
        ca_path = cfg.ca_path if not simulation else ""
        if not simulation and not ca_path:
            raise BrokerError(
                "正式環境下單需要 CA 憑證，請在 .env 設定 "
                f"{cfg.ca_path_env} / {cfg.ca_passwd_env}"
            )
        try:
            import shioaji as sj
        except ImportError as exc:  # pragma: no cover - 環境問題
            raise BrokerError("尚未安裝 shioaji，請執行 pip install shioaji") from exc

        self.sj = sj
        api = sj.Shioaji(simulation=simulation)
        try:
            # force_refresh：1.7.6 起若 API Key 底下有 signed=False 的帳戶，
            # 沿用本地 token pool 會回 406 Account Not Acceptable；強制換新 token 可避開。
            self.accounts = api.login(
                api_key=cfg.api_key,
                secret_key=cfg.secret_key,
                force_refresh=True,
            ) or []
        except Exception as exc:
            message = redact_secrets(f"{type(exc).__name__}: {exc}", cfg.api_key, cfg.secret_key)
            raise BrokerError(f"Shioaji 登入失敗：{message}") from exc
        self.api = api

        if not simulation:
            try:
                api.activate_ca(ca_path=ca_path, ca_passwd=cfg.ca_passwd)
            except TypeError:
                account = getattr(api, "futopt_account", None)
                person_id = getattr(account, "person_id", None)
                api.activate_ca(
                    ca_path=ca_path, ca_passwd=cfg.ca_passwd, person_id=person_id
                )
            except Exception as exc:
                raise BrokerError(f"CA 憑證啟用失敗：{exc}") from exc

        self._install_callbacks()
        self._install_order_callback()
        self._subscribe_trade()
        self._connected = True
        mode = "模擬" if simulation else "正式"
        log.info("Shioaji 登入成功（%s環境，%d 個帳戶）", mode, len(self.accounts))
        return self

    def _install_callbacks(self) -> None:
        def _on_tick(exchange, tick):  # noqa: ANN001
            try:
                self._handle_tick(tick)
            except Exception as exc:  # pragma: no cover - callback 不應中斷
                log.debug("tick callback 錯誤：%s", exc)

        def _on_bidask(exchange, bidask):  # noqa: ANN001
            try:
                self._handle_bidask(bidask)
            except Exception as exc:  # pragma: no cover
                log.debug("bidask callback 錯誤：%s", exc)

        try:
            self.api.set_on_tick_fop_v1_callback(_on_tick)
            self.api.set_on_bidask_fop_v1_callback(_on_bidask)
        except Exception as exc:  # pragma: no cover - 需真實環境
            raise BrokerError(f"行情 callback 註冊失敗：{exc}") from exc

    def _install_order_callback(self) -> None:
        """註冊 order/deal callback；callback 只記錄，不阻塞。"""
        try:
            self.api.set_order_callback(self._on_order_event)
        except Exception as exc:  # pragma: no cover - 需真實環境
            raise BrokerError(f"委託回報 callback 註冊失敗：{exc}") from exc

    def _subscribe_trade(self) -> None:
        """訂閱期貨帳戶回報；失敗時保留 polling fallback，但標記未訂閱。"""
        account = getattr(self.api, "futopt_account", None)
        if account is None:
            log.warning("沒有 futopt_account，略過交易回報訂閱")
            return
        try:
            self.api.subscribe_trade(account)
            self.order_report_subscribed = True
            log.info("已訂閱期貨交易回報")
        except Exception as exc:  # pragma: no cover - 需真實環境
            self.order_report_subscribed = False
            log.warning("交易回報訂閱失敗，將使用 update_status polling：%s", exc)

    def _on_order_event(self, stat: Any, message: Any) -> None:
        try:
            payload = dict(message or {})
            event = {
                "state": _enum_text(stat),
                "event_id": payload.get("event_id"),
                "operation": payload.get("operation"),
                "order_id": (payload.get("order") or {}).get("id"),
                "trade_id": payload.get("trade_id"),
                "code": payload.get("code"),
                "price": payload.get("price"),
                "quantity": payload.get("quantity"),
                "ts": datetime.now(tz=TAIPEI).isoformat(),
            }
            self.order_events.append(event)
            self._last_order_event = event
            log.info("order event %s id=%s", event["state"], event.get("event_id"))
        except Exception as exc:  # pragma: no cover - callback 不應中斷
            log.debug("order callback 解析失敗：%s", exc)

    def order_health(self) -> Dict[str, Any]:
        """讀取 process-local trade cache health；不做 API 呼叫。"""
        if self.api is None:
            return {"available": False, "reason": "not_connected"}
        account = getattr(self.api, "futopt_account", None)
        if account is None:
            return {"available": False, "reason": "no_futopt_account"}
        try:
            health = self.api.trade_cache_health(account)
            return {
                "available": True,
                "state": _enum_text(getattr(health, "state", health)),
                "reasons": list(getattr(health, "reasons", []) or []),
                "report_subscribed": self.order_report_subscribed,
                "last_event_id": (self._last_order_event or {}).get("event_id"),
            }
        except Exception as exc:  # pragma: no cover - 需真實環境
            return {"available": False, "reason": f"{type(exc).__name__}: {exc}"}

    def reconcile_orders(self) -> Dict[str, Any]:
        """帳號層級 update_status，修復漏回報與 trade cache health。"""
        if self.api is None:
            return {"ok": False, "reason": "not_connected"}
        account = getattr(self.api, "futopt_account", None)
        if account is None:
            return {"ok": False, "reason": "no_futopt_account"}
        try:
            self.api.update_status(account)
            return {"ok": True, "health": self.order_health()}
        except Exception as exc:  # pragma: no cover - 需真實環境
            return {"ok": False, "reason": f"{type(exc).__name__}: {exc}"}

    # -- 行情 -------------------------------------------------------------
    @staticmethod
    def _to_datetime(value: Any) -> datetime:
        if isinstance(value, datetime):
            return value if value.tzinfo else value.replace(tzinfo=TAIPEI)
        if isinstance(value, (tuple, list)) and len(value) >= 6:
            parts = list(value) + [0] * 7
            return datetime(
                int(parts[0]),
                int(parts[1]),
                int(parts[2]),
                int(parts[3]),
                int(parts[4]),
                int(parts[5]),
                int(parts[6]),
                tzinfo=TAIPEI,
            )
        if isinstance(value, str):
            try:
                parsed = datetime.fromisoformat(value)
                return parsed if parsed.tzinfo else parsed.replace(tzinfo=TAIPEI)
            except ValueError:
                pass
        return datetime.now(tz=TAIPEI)

    def _symbol(self, code: Any) -> Optional[str]:
        return self._code_to_symbol.get(str(code)) if code is not None else None

    def _handle_tick(self, tick: Any) -> None:
        symbol = self._symbol(getattr(tick, "code", None))
        if symbol is None:
            return
        price = _as_float(getattr(tick, "close", 0))
        if price <= 0:
            return
        quote = self._quotes.get(symbol, {})
        item = Tick(
            symbol=symbol,
            ts=self._to_datetime(getattr(tick, "datetime", None)),
            price=price,
            volume=_as_float(getattr(tick, "volume", 0)),
            bid=quote.get("bid") or None,
            ask=quote.get("ask") or None,
            bid_volume=quote.get("bid_volume", 0.0),
            ask_volume=quote.get("ask_volume", 0.0),
        )
        self.latest[symbol] = item
        try:
            self.tick_queue.put_nowait(item)
        except queue.Full:  # pragma: no cover
            try:
                self.tick_queue.get_nowait()
                self.tick_queue.put_nowait(item)
            except queue.Empty:
                pass

    def _handle_bidask(self, bidask: Any) -> None:
        symbol = self._symbol(getattr(bidask, "code", None))
        if symbol is None:
            return

        def levels(prices: Any, volumes: Any) -> tuple:
            result = []
            for price, volume in zip(list(prices or []), list(volumes or [])):
                p = _as_float(price)
                if p <= 0:
                    continue
                result.append(PriceLevel(price=p, volume=_as_float(volume)))
            return tuple(result)

        bids = levels(
            getattr(bidask, "bid_price", None),
            getattr(bidask, "bid_volume", None),
        )
        asks = levels(
            getattr(bidask, "ask_price", None),
            getattr(bidask, "ask_volume", None),
        )
        bids = tuple(sorted(bids, key=lambda level: level.price, reverse=True))
        asks = tuple(sorted(asks, key=lambda level: level.price))
        book = OrderBook(
            symbol=symbol,
            ts=self._to_datetime(getattr(bidask, "datetime", None)),
            bids=bids,
            asks=asks,
        )
        self._books[symbol] = book
        bid = book.best_bid or 0.0
        ask = book.best_ask or 0.0
        bid_vol = bids[0].volume if bids else 0.0
        ask_vol = asks[0].volume if asks else 0.0
        self._quotes[symbol] = {
            "bid": bid,
            "ask": ask,
            "bid_volume": bid_vol,
            "ask_volume": ask_vol,
        }
        existing = self.latest.get(symbol)
        if existing is not None:
            self.latest[symbol] = dataclasses.replace(
                existing,
                bid=bid or None,
                ask=ask or None,
                bid_volume=bid_vol,
                ask_volume=ask_vol,
            )

    def book_for(self, symbol: str) -> Optional[OrderBook]:
        return self._books.get(symbol)

    # -- 商品 -------------------------------------------------------------
    @staticmethod
    def _choose_front(infos: List[Any], preferred_size: Optional[float] = None) -> Any:
        """優先連續近月（R1）；同一標的有大小型契約時，先篩選符合設定乘數者。"""
        pool = list(infos)
        if preferred_size:
            tolerance = max(1.0, float(preferred_size) * 0.01)
            matching = [
                info
                for info in pool
                if abs(_as_float(getattr(info, "contract_size", 0)) - float(preferred_size))
                <= tolerance
            ]
            if not matching:
                matching = [
                    info
                    for info in pool
                    if abs(_as_float(getattr(info, "multiplier", 0)) - float(preferred_size))
                    <= tolerance
                ]
            if matching:
                pool = matching

        for info in pool:
            if str(getattr(info, "code", "")).endswith("R1"):
                return info
        now = datetime.now(tz=TAIPEI)
        current = f"{now.year:04d}{now.month:02d}"
        dated = [
            info
            for info in pool
            if str(getattr(info, "delivery_month", "") or "") >= current
        ]
        candidates = dated or pool
        return sorted(candidates, key=lambda i: str(getattr(i, "delivery_month", "") or ""))[0]

    def resolve(self, spec: ContractSpec) -> ContractSpec:
        """解析並快取契約；回傳補上 Shioaji 規格的 ContractSpec。"""
        if spec.underlying in self._contracts:
            return self._resolved_specs[spec.underlying]

        api = self.api
        if api is None:
            raise BrokerError("尚未登入 Shioaji")

        infos: List[Any] = []
        if spec.product:
            try:
                infos = list(api.contracts.futures(spec.product) or [])
            except Exception as exc:
                raise BrokerError(f"查詢期貨商品 {spec.product} 失敗：{exc}") from exc
        else:
            base = api.contracts.get(spec.underlying)
            if base is None:
                raise BrokerError(
                    f"找不到標的 {spec.underlying}；請確認是有效股票代碼，"
                    "或在設定檔填入 product（期貨商品代碼）。"
                )
            infos = list(api.contracts.futures_by_underlying(base) or [])

        if not infos:
            raise BrokerError(f"{spec.underlying} 找不到對應的股票期貨契約")

        chosen = self._choose_front(infos, spec.multiplier)
        code = str(getattr(chosen, "code", "") or "")
        contract = api.contracts.get(code) or chosen

        changes: Dict[str, Any] = {}
        size = _as_float(getattr(chosen, "contract_size", 0)) or _as_float(
            getattr(chosen, "multiplier", 0)
        )
        if size >= 1:
            changes["multiplier"] = size
        tick = _as_float(getattr(chosen, "tick", 0))
        if tick > 0:
            changes["tick"] = tick
        last_td = getattr(chosen, "last_trading_date", None)
        if last_td:
            changes["last_trading_date"] = last_td
        month = getattr(chosen, "delivery_month", None)
        if month:
            changes["delivery_month"] = str(month)

        resolved = dataclasses.replace(spec, **changes)
        self._contracts[spec.underlying] = contract
        self._resolved_specs[spec.underlying] = resolved
        self._code_to_symbol[code] = spec.underlying
        target = getattr(chosen, "target_code", None)
        if target:
            self._code_to_symbol[str(target)] = spec.underlying

        log.info(
            "解析契約 %s → %s（%s，乘數 %.0f）",
            spec.underlying,
            code,
            getattr(chosen, "name", ""),
            resolved.multiplier,
        )
        return resolved

    def contract_for(self, spec: ContractSpec):
        if spec.underlying not in self._contracts:
            self.resolve(spec)
        return self._contracts[spec.underlying]

    def symbol_for_code(self, code: Any) -> Optional[str]:
        return self._symbol(code)

    def subscribe(self, spec: ContractSpec) -> None:
        if self.api is None:
            raise BrokerError("尚未登入 Shioaji")
        key = spec.underlying
        if key in self._subscribed:
            return
        contract = self.contract_for(spec)
        sj = self.sj
        try:
            self.api.subscribe(contract, quote_type=sj.QuoteType.Tick)
            self.api.subscribe(contract, quote_type=sj.QuoteType.BidAsk)
        except Exception as exc:  # pragma: no cover - 需真實環境
            raise BrokerError(f"{spec.underlying} 訂閱行情失敗：{exc}") from exc
        self._subscribed.add(key)
        log.info("%s 已訂閱即時行情", spec.underlying)

    def snapshot(self, spec: ContractSpec) -> Dict[str, float]:
        contract = self.contract_for(spec)
        try:
            snaps = self.api.snapshots([contract])
        except Exception as exc:
            raise BrokerError(f"{spec.underlying} 取得快照失敗：{exc}") from exc
        if not snaps:
            raise BrokerError(f"{spec.underlying} 沒有可用快照（可能非交易時段）")
        snap = snaps[0]
        return {
            "close": _as_float(getattr(snap, "close", 0)),
            "bid": _as_float(getattr(snap, "buy_price", 0)),
            "ask": _as_float(getattr(snap, "sell_price", 0)),
        }

    # -- 資源釋放 ---------------------------------------------------------
    def close(self) -> None:
        if self.api is None or not self._connected:
            return
        try:
            for symbol in list(self._subscribed):
                spec = self._resolved_specs.get(symbol)
                if spec is None:
                    continue
                contract = self._contracts.get(symbol)
                if contract is None:
                    continue
                for quote_type in (self.sj.QuoteType.Tick, self.sj.QuoteType.BidAsk):
                    try:
                        self.api.unsubscribe(contract, quote_type=quote_type)
                    except Exception:  # pragma: no cover
                        pass
        finally:
            try:
                self.api.clear_order_callback()
            except Exception:  # pragma: no cover
                pass
            try:
                self.api.unsubscribe_trade(getattr(self.api, "futopt_account", None))
            except Exception:  # pragma: no cover
                pass
            try:
                self.api.logout()
            except Exception:  # pragma: no cover
                pass
            self._connected = False
            self._books.clear()
            log.info("Shioaji 已登出")


class ShioajiBroker(Broker):
    """真正送到永豐的券商轉接（可切 simulation / production）。"""

    def __init__(self, session: ShioajiSession, config: Config):
        super().__init__()
        self.session = session
        self.config = config
        self._positions: Dict[str, Position] = {}
        self._realized = 0.0
        self._fees = 0.0
        self._taxes = 0.0
        self._account_cache: Optional[Any] = None
        self._account_cache_ts = 0.0
        self._unresolved_order: str | None = None

    # -- 查詢 -------------------------------------------------------------
    @property
    def positions(self) -> Dict[str, Position]:
        return self._positions

    @property
    def realized_pnl(self) -> float:
        return self._realized

    def account_snapshot(self, force: bool = False) -> Any:
        """期貨保證金 + 本地部位快照；5 秒 TTL 避免打爆帳務 API。"""
        from ..models import AccountSnapshot

        now = time.monotonic()
        if (
            not force
            and self._account_cache is not None
            and now - self._account_cache_ts < 5.0
        ):
            return self._account_cache

        positions = [p for p in self._positions.values() if p.qty]
        equity = self.config.risk.equity + self._realized - self._fees - self._taxes
        equity += self.unrealized_pnl()
        available = None
        initial = None
        maintenance = None
        margin_call = None
        risk_indicator = None
        source = "local_fallback"
        stale = True
        try:
            api = self.session.api
            margin = api.margin(account=self._account())
            margin_equity = _as_float(getattr(margin, "equity", None), float("nan"))
            margin_available = _as_float(getattr(margin, "available_margin", None), float("nan"))
            margin_initial = _as_float(getattr(margin, "initial_margin", None), float("nan"))
            if not all(isfinite(v) for v in (margin_equity, margin_available, margin_initial)) or margin_initial < 0:
                raise ValueError("missing or invalid required broker margin fields")
            equity, available, initial = margin_equity, margin_available, margin_initial
            maintenance = _as_float(getattr(margin, "maintenance_margin", 0)) or None
            margin_call = _as_float(getattr(margin, "margin_call", 0)) or None
            risk_indicator = _as_float(getattr(margin, "risk_indicator", 0)) or None
            source = "shioaji"
            stale = False
        except Exception as exc:  # pragma: no cover - 需真實環境
            log.debug("查詢帳務快照失敗，使用本地 fallback：%s", exc)

        margin_used = initial if initial is not None else self.margin_used
        if available is None:
            available = max(0.0, equity - margin_used)
        snapshot = AccountSnapshot(
            ts=datetime.now(tz=TAIPEI),
            equity=equity,
            realized_pnl=self._realized,
            unrealized_pnl=self.unrealized_pnl(),
            margin_used=margin_used,
            positions=positions,
            available_margin=available,
            initial_margin=initial,
            maintenance_margin=maintenance,
            margin_call=margin_call,
            risk_indicator=risk_indicator,
            source=source,
            stale=stale,
        )
        self._account_cache = snapshot
        self._account_cache_ts = now
        return snapshot

    @property
    def equity(self) -> float:
        return self.account_snapshot().equity

    @property
    def margin_used(self) -> float:
        total = 0.0
        for symbol, pos in self._positions.items():
            if pos.qty == 0:
                continue
            price = self._last_prices.get(symbol, pos.avg_price)
            rate = getattr(pos, "margin_rate", 0.162)
            total += abs(pos.qty) * price * pos.multiplier * rate
        return total

    # -- 下單 -------------------------------------------------------------
    def _account(self):
        account = getattr(self.session.api, "futopt_account", None)
        if account is None:
            raise BrokerError("此帳號沒有期貨帳戶，無法下單（請確認已開立期貨帳戶）")
        return account

    @staticmethod
    def _status_text(trade) -> str:
        try:
            return _enum_text(trade.status.status)
        except Exception:  # pragma: no cover
            return "Unknown"

    def _wait_for(self, trade) -> str:
        api = self.session.api
        wait_sec = float(self.config.execution.order_timeout_sec)

        def poll() -> str:
            deadline = time.monotonic() + wait_sec
            status = self._status_text(trade)
            while classify_status(status) not in TERMINAL_STATES and time.monotonic() < deadline:
                time.sleep(min(0.2, max(0, deadline - time.monotonic())))
                try:
                    api.update_status(trade=trade)
                except Exception as exc:
                    log.debug("update_status 失敗：%s", type(exc).__name__)
                status = self._status_text(trade)
            return status

        status = poll()
        if classify_status(status) in TERMINAL_STATES:
            return status
        try:
            api.cancel_order(trade)
        except Exception as exc:
            log.warning("取消請求異常，需核對券商終態：%s", type(exc).__name__)
        return poll()  # 發出取消請求不代表取消完成。

    def place_market_order(
        self,
        spec: ContractSpec,
        side: Side,
        qty: int,
        ref_price: float,
        ts: Optional[datetime] = None,
        reason: str = "",
        reduce_only: bool = False,
    ) -> Fill:
        # ── 最底層硬性風控（不可被 engine 層 bug 繞過）──
        from ..execution.kill_switch import KillSwitch

        if self._unresolved_order:
            raise BrokerError(f"未確認委託結果，已暫停送單並須人工對帳：{self._unresolved_order}")
        if KillSwitch().active and not reduce_only:
            raise OrderRejected("KILL_SWITCH 已啟動，拒絕開新倉")
        if qty <= 0:
            raise ValueError("qty 必須 > 0")
        hard_cap = getattr(self.config.risk, "max_order_contracts", 0)
        if hard_cap and qty > hard_cap:
            raise OrderRejected(f"單筆口數 {qty} 超過硬上限 {hard_cap}，拒絕下單")
        # ── 帳務/保證金 fail-closed（R5+R6）：production 才強制；simulation/paper 略過 ──
        if not self.config.shioaji_simulation:
            snap = self.account_snapshot()
            if snap.stale:
                raise BrokerError("帳務查詢失敗（stale），拒絕下單以保護資金")
            if snap.margin_call is not None and snap.margin_call > 0:
                raise OrderRejected("保證金追繳（margin_call）未平，拒絕新倉")
            if snap.available_margin is not None and snap.available_margin <= 0:
                raise OrderRejected("可用保證金不足，拒絕下單")
        session = self.session
        api = session.api
        sj = session.sj
        contract = session.contract_for(spec)
        account = self._account()

        book = session.book_for(spec.underlying)
        base = 0.0
        if book is not None:
            age = (datetime.now(tz=TAIPEI) - book.ts).total_seconds()
            if 0 <= age <= 5.0:
                base = (book.best_ask if side is Side.BUY else book.best_bid) or 0.0
                if base > 0:
                    log.debug(
                        "%s order book spread=%.4f bid_depth=%.0f ask_depth=%.0f",
                        spec.underlying,
                        book.spread or 0.0,
                        book.bid_depth,
                        book.ask_depth,
                    )
        if base <= 0:
            snap = session.snapshot(spec)
            base = snap["ask"] if side is Side.BUY else snap["bid"]
            if base <= 0:
                base = ref_price or snap["close"]
        if base <= 0:
            raise OrderRejected(f"{spec.underlying} 沒有有效報價，放棄下單")
        price = spec.marketable_price(base, side is Side.BUY)

        order = sj.FuturesOrder(
            price=float(price),
            quantity=int(qty),
            action=sj.Action.Buy if side is Side.BUY else sj.Action.Sell,
            price_type=sj.FuturesPriceType.LMT,
            time_in_force=sj.TimeInForce.IOC,
            octype=sj.FuturesOCType.Auto,
            account=account,
        )
        # 呼叫 SDK 前先關閘；例外不證明沒有送出。僅已核對終態可在此解除。
        self._unresolved_order = f"{spec.underlying}：送單結果未確認"
        try:
            trade = api.place_order(contract, order)
        except Exception as exc:
            raise BrokerError(f"{spec.underlying} 送單結果不明，須人工對帳") from exc

        status = self._wait_for(trade)
        state = classify_status(status)
        if state not in TERMINAL_STATES:
            order_id = getattr(getattr(trade, "order", None), "id", None)
            self._unresolved_order = f"{spec.underlying}：ID={order_id or '?'}，狀態 {status}"
            raise BrokerError(f"未取得委託終態，須人工對帳：{self._unresolved_order}")
        reported_qty = getattr(trade.status, "deal_quantity", None)
        reported_deals = getattr(trade.status, "deals", None)
        if state is OrderState.REJECTED:
            if reported_qty not in (None, 0) or reported_deals:
                raise BrokerError(f"{spec.underlying} 拒單回報與成交資料矛盾，須人工對帳")
            self._unresolved_order = None
            raise OrderRejected(f"{spec.underlying} 委託 {status}：{reason}")

        # Cancelled 可能是 IOC 完全未成交（正常 no-fill），也可能是部分成交後取消。
        # 只有實際 deal_quantity/deals > 0 才建立 Fill；不得用 requested_qty 猜。
        try:
            fill = self._trade_to_fill(spec, side, qty, trade, price, ts, reason)
        except OrderRejected:
            if state is not OrderState.CANCELLED or reported_qty != 0 or reported_deals:
                raise BrokerError(f"{spec.underlying} 終態缺少可核對成交量，須人工對帳") from None
            self._unresolved_order = None
            raise
        if (fill.qty > qty or (state is OrderState.FILLED and fill.qty != qty)
                or (reported_qty is not None and reported_qty != fill.qty)):
            raise BrokerError(f"{spec.underlying} 終態與成交口數不符，須人工對帳")
        delta = apply_fill(self._positions, spec, fill)
        self._realized += delta
        self._fees += fill.fee
        self._taxes += fill.tax
        self._last_prices[spec.underlying] = fill.price
        self._unresolved_order = None
        return fill

    def _trade_to_fill(
        self,
        spec: ContractSpec,
        side: Side,
        requested_qty: int,
        trade,
        fallback_price: float,
        ts: Optional[datetime],
        reason: str,
    ) -> Fill:
        status_obj = trade.status
        deals = list(getattr(status_obj, "deals", None) or [])
        filled_qty = 0
        notional = 0.0
        for deal in deals:
            q = int(_as_float(getattr(deal, "quantity", 0)))
            p = _as_float(getattr(deal, "price", 0))
            if q > 0 and p > 0:
                filled_qty += q
                notional += p * q

        if filled_qty == 0:
            deal_qty = int(_as_float(getattr(status_obj, "deal_quantity", 0)))
            if deal_qty > 0:
                filled_qty = deal_qty
                notional = filled_qty * fallback_price
        if filled_qty <= 0:
            raise OrderRejected(
                f"{spec.underlying} 委託未成交或無成交量（狀態 {self._status_text(trade)}）"
            )

        price = notional / filled_qty if notional > 0 else fallback_price
        fee = float(self.config.costs.fee_per_contract) * filled_qty
        tax = float(self.config.costs.tax_rate) * price * filled_qty * spec.multiplier
        return Fill(
            symbol=spec.underlying,
            side=side,
            qty=filled_qty,
            price=price,
            ts=ts or datetime.now(tz=TAIPEI),
            fee=fee,
            tax=tax,
            reason=reason,
            order_id=str(getattr(getattr(trade, "order", None), "id", "") or "") or None,
        )

    # -- 同步既有部位 -----------------------------------------------------
    def sync_positions(self, specs: List[ContractSpec]) -> None:
        api = self.session.api
        by_symbol = {s.underlying: s for s in specs}
        try:
            raw = api.list_positions(account=self._account())
            if raw is None:
                raise ValueError("missing positions response")
        except Exception as exc:
            raise BrokerError("查詢既有部位失敗，無法確認帳務") from exc

        positions: Dict[str, Position] = {}
        for item in raw:
            code = getattr(item, "code", None)
            symbol = self.session.symbol_for_code(code)
            if symbol is None or symbol not in by_symbol:
                continue
            qty = int(_as_float(getattr(item, "quantity", 0)))
            direction = _enum_text(getattr(item, "direction", ""))
            if qty == 0:
                continue
            if qty < 0 or direction not in ("Buy", "Sell") or symbol in positions:
                raise BrokerError(f"{symbol} 部位報表方向或合約歸屬不明，須人工對帳")
            if direction == "Sell":
                qty = -qty
            price = _as_float(getattr(item, "price", 0))
            if not isfinite(price) or price <= 0:
                raise BrokerError(f"{symbol} 部位報表缺少有效成本")
            spec = by_symbol[symbol]
            pos = Position(
                symbol=symbol, qty=qty, avg_price=price, multiplier=spec.multiplier
            )
            previous = self._positions.get(symbol)
            if previous is not None and previous.qty == qty:
                # 定期對帳不應抹掉本地停損/停利/進場時間
                pos.stop_price = previous.stop_price
                pos.take_profit_price = previous.take_profit_price
                pos.opened_ts = previous.opened_ts
                pos.entry_fees = previous.entry_fees
                pos.entry_tax = previous.entry_tax
            setattr(pos, "margin_rate", spec.margin_rate)
            positions[symbol] = pos
        self._positions = positions
        self._account_cache_ts = 0.0
        if positions:
            log.warning(
                "偵測到既有部位：%s（將沿用並由風控接管）",
                {s: p.qty for s, p in positions.items()},
            )

    def shutdown(self) -> None:
        self.session.close()
