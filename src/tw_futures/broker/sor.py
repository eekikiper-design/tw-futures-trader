"""永豐海期（SOR）下單介面：把 PySorClient.send_order 包成 Broker.place_market_order。

供 SpreadBroker3 的 TWN/MTWN 腿使用（TXF 腿用 ShioajiBroker）。

關鍵約定：
- `spec.underlying` = SOR 契約代碼（如 "MTWN.2701"／"TWN.2701"），不解析月份。
- 連線在 `__init__` 完成（PySorClient 需 chdir 到 spf-twn 載 DLL）。
- `place_market_order` 送單後輪詢 FrfOrd 回報，依 OrderSt/CumQty/LastMessage 組 Fill。
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional

from ..contracts import ContractSpec
from ..models import Fill, Position, Side
from .base import Broker, BrokerError, OrderRejected

# SOR 下單回報：OrderSt=111 表示成交完成（參考今日實單驗證 009021/009116）
FILLED_ORDER_ST = {"111"}
REJECT_KEYWORDS = ("8042", "99qb")

# SOR「下單」主機（與 test_sor_order.py 的 HOSTS 一致，port 6003）。
# 注意：spf-twn/config.json 的 "host"（203.66.91.31:443）是 MDC 行情主機，不是下單主機；
# 下單務必用這裡的 test/prod，勿拿 config.json 的 host 送單。
SOR_HOSTS = {
    "test": "218.32.76.112:6003",
    "prod": "210.59.255.56:6003",
}


class SorBroker(Broker):
    def __init__(self, config_path: str, *, env: str = "test",
                 host: Optional[str] = None, user: Optional[str] = None,
                 pwd: Optional[str] = None, poll_timeout: float = 15.0) -> None:
        super().__init__()
        self._positions: Dict[str, Position] = {}
        self._poll_timeout = poll_timeout

        cfg_path = Path(config_path)
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        spf_dir = str(cfg_path.parent)
        # 下單主機由 env 決定（config.json 的 host 是 MDC 行情主機，非下單主機）
        host = host or SOR_HOSTS.get(env)
        if not host:
            raise BrokerError(f"SOR 下單 env 未知：{env}（可選 {sorted(SOR_HOSTS)}）")
        if env == "prod" and os.environ.get("ENABLE_LIVE_TRADING", "").lower() != "true":
            raise BrokerError("SOR 正式環境需 ENABLE_LIVE_TRADING=true（與 TXF 三道鎖對齊）")
        user = user or cfg.get("user")
        pwd = pwd or cfg.get("pwd")
        if not user or not pwd:
            raise BrokerError("SOR config 缺 user/pwd")

        # PySorClient 需從 spf-twn 載 DLL，且 import 需 spf-twn 在 sys.path
        sys.path.insert(0, spf_dir)
        prev_cwd = os.getcwd()
        os.chdir(spf_dir)
        try:
            import PySorClient as sor
            self._client = sor.SorClient()
            ok = asyncio.run(self._client.connect(host, user, pwd))
        finally:
            os.chdir(prev_cwd)
        if not ok:
            raise BrokerError(f"SOR 連線失敗：{host}")
        accounts = self._client.get_accounts()
        if not accounts:
            raise BrokerError("SOR 無海期帳戶")
        self._account = accounts[0]

    # -- Broker 抽象 ------------------------------------------------------
    @property
    def positions(self) -> Dict[str, Position]:
        return self._positions

    @property
    def equity(self) -> float:
        return 0.0

    @property
    def margin_used(self) -> float:
        return 0.0

    @property
    def realized_pnl(self) -> float:
        return 0.0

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
        contract = spec.underlying
        if not contract or qty <= 0:
            raise ValueError(f"SOR 下單需契約代碼與正口數：{contract} qty={qty}")

        pos_eff = "C" if reduce_only else "A"
        side_code = "B" if side is Side.BUY else "S"
        req = ["", "", self._account.bkno, self._account.ivac, self._account.subac,
               side_code, contract, "R", "L", f"{ref_price}", "", str(qty),
               pos_eff, "", "", "", "SMX", "", ""]

        before = set(self._client.all_orders.get("FrfOrd", {}).keys())
        sent = self._client.send_order(self._account.account_id, "FrfNew", req)
        if not sent:
            raise BrokerError(f"SOR 送單失敗：{contract}")

        order = self._wait_for_new_order(before, contract)
        if order is None:
            raise BrokerError(f"SOR 未收到回報（{contract}）：須人工對帳")
        return self._to_fill(order, spec, side, qty, ref_price, ts, reason)

    # -- 內部 --------------------------------------------------------------
    def _wait_for_new_order(self, before: set, contract: str):
        deadline = time.monotonic() + self._poll_timeout
        while time.monotonic() < deadline:
            table = self._client.all_orders.get("FrfOrd", {})
            new = [oid for oid in table if oid not in before
                   and table[oid].get_field("Symbol") == contract]
            if new:
                return table[new[-1]]
            time.sleep(0.5)
        return None

    def _to_fill(self, order, spec, side, qty, ref_price, ts, reason) -> Fill:
        st = order.get_field("OrderSt")
        cum = int(float(order.get_field("CumQty") or 0))
        price = float(order.get_field("OrgPri") or ref_price)
        msg = order.get_field("LastMessage") or ""
        low = msg.lower()
        if any(k in low for k in REJECT_KEYWORDS):
            raise OrderRejected(f"{spec.underlying} 下單被拒：{msg}")
        if st not in FILLED_ORDER_ST or cum <= 0:
            raise BrokerError(f"{spec.underlying} 未成交（OrderSt={st} CumQty={cum}）：{msg}")
        if ts is None:
            ts = datetime.now().astimezone()
        fill = Fill(symbol=spec.underlying, side=side, qty=cum, price=price,
                    ts=ts, fee=0.0, tax=0.0, reason=reason)
        self._apply_position(spec, side, cum, price, ts)
        return fill

    def _apply_position(self, spec, side, qty, price, ts) -> None:
        symbol = spec.underlying
        cur = self._positions.get(symbol)
        delta = qty * side.sign
        if cur is None:
            self._positions[symbol] = Position(symbol=symbol, qty=delta,
                                               avg_price=price, multiplier=spec.multiplier)
        else:
            new_qty = cur.qty + delta
            if new_qty == 0:
                del self._positions[symbol]
            else:
                cur.qty = new_qty
                if delta != 0 and abs(delta) == qty:
                    cur.avg_price = price

    def shutdown(self) -> None:
        try:
            if getattr(self._client, "logout", None):
                self._client.logout()
        except Exception:
            pass

    def describe(self) -> str:
        return f"SorBroker({self._account.account_id if self._account else '?'})"
