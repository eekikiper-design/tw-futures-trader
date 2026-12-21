"""委託／成交持久化對帳（Single Source of Truth）。

依「先落盤、再下單；重啟先對帳、對平才放行」的原則，本模組是本機唯一真實狀態：
- 送單前先寫 orders（PENDING_SUBMIT）並 COMMIT，再呼叫 API；Timeout/斷線標 UNKNOWN，不標 FAILED。
- 成交一律 INSERT OR IGNORE 進 fills（UNIQUE(broker_order_id, exec_id) 去重），部位由 SUM(fill_qty) 重算。
- 啟動時讀 system_state.trading_mode，未結案委託用 open_orders() 撈出做三方核對。

SQLite 開啟 WAL + synchronous=FULL + busy_timeout，適合中低頻跨市場價差。
"""

from __future__ import annotations

import sqlite3
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..constants import TAIPEI

PENDING_SUBMIT = "PENDING_SUBMIT"
SUBMITTED = "SUBMITTED"
PARTIAL_FILL = "PARTIAL_FILL"
FILLED = "FILLED"
CANCELLED = "CANCELLED"
REJECTED = "REJECTED"
UNKNOWN = "UNKNOWN"
ABORTED = "ABORTED"

# 重啟時需向券商核對的未結案狀態
OPEN_STATUSES = (PENDING_SUBMIT, SUBMITTED, PARTIAL_FILL, UNKNOWN)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    client_order_id TEXT PRIMARY KEY,
    group_id        TEXT NOT NULL,
    broker_order_id TEXT,
    exchange        TEXT NOT NULL,
    symbol          TEXT NOT NULL,
    side            TEXT NOT NULL,
    qty             INTEGER NOT NULL,
    filled_qty      INTEGER NOT NULL DEFAULT 0,
    price           REAL,
    status          TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fills (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    client_order_id TEXT,
    broker_order_id TEXT NOT NULL,
    exec_id         TEXT NOT NULL,
    symbol          TEXT NOT NULL,
    side            TEXT NOT NULL,
    fill_qty        INTEGER NOT NULL,
    fill_price      REAL NOT NULL,
    fill_time       TEXT NOT NULL,
    source          TEXT NOT NULL,
    UNIQUE(broker_order_id, exec_id)
);
CREATE TABLE IF NOT EXISTS system_state (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def new_client_order_id(prefix: str = "SPD") -> str:
    """本機生成冪等鍵；UNIQUE 衝突代表該訊號已處理過。"""
    return f"{prefix}_{datetime.now(TAIPEI).strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:12]}"


class OrderLedger:
    """唯一真實狀態的 SQLite 委託／成交帳本。"""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA synchronous = FULL")
        self._conn.execute("PRAGMA busy_timeout = 5000")
        self._conn.executescript(_SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @staticmethod
    def _now(now: Optional[datetime]) -> str:
        return (now or datetime.now(TAIPEI)).isoformat()

    # ---- 落盤（outbox）----

    def record_intent(self, *, group_id: str, exchange: str, symbol: str, side: str, qty: int,
                      price: Optional[float] = None, client_order_id: Optional[str] = None,
                      now: Optional[datetime] = None) -> str:
        """送單前落盤 PENDING_SUBMIT（冪等）。回傳 client_order_id。"""
        cid = client_order_id or new_client_order_id()
        ts = self._now(now)
        with self._lock:
            self._conn.execute(
                "INSERT INTO orders (client_order_id, group_id, broker_order_id, exchange, symbol, "
                "side, qty, filled_qty, price, status, created_at, updated_at) "
                "VALUES (?, ?, NULL, ?, ?, ?, ?, 0, ?, ?, ?, ?)",
                (cid, group_id, exchange, symbol, side, qty, price, PENDING_SUBMIT, ts, ts),
            )
            self._conn.commit()
        return cid

    def _transition(self, client_order_id: str, status: str, broker_order_id: Optional[str] = None,
                    now: Optional[datetime] = None) -> None:
        ts = self._now(now)
        with self._lock:
            self._conn.execute(
                "UPDATE orders SET status = ?, broker_order_id = COALESCE(?, broker_order_id), "
                "updated_at = ? WHERE client_order_id = ?",
                (status, broker_order_id, ts, client_order_id),
            )
            self._conn.commit()

    def mark_submitted(self, client_order_id: str, broker_order_id: str, now: Optional[datetime] = None) -> None:
        self._transition(client_order_id, SUBMITTED, broker_order_id=broker_order_id, now=now)

    def mark_rejected(self, client_order_id: str, now: Optional[datetime] = None) -> None:
        self._transition(client_order_id, REJECTED, now=now)

    def mark_unknown(self, client_order_id: str, now: Optional[datetime] = None) -> None:
        """Timeout／斷線：標 UNKNOWN，絕不標 FAILED（進入待查）。"""
        self._transition(client_order_id, UNKNOWN, now=now)

    def mark_cancelled(self, client_order_id: str, now: Optional[datetime] = None) -> None:
        self._transition(client_order_id, CANCELLED, now=now)

    def mark_aborted(self, client_order_id: str, now: Optional[datetime] = None) -> None:
        """券商端查無此單：標 ABORTED，不可盲目自動補送。"""
        self._transition(client_order_id, ABORTED, now=now)

    # ---- 成交去重 ----

    def record_fill(self, *, client_order_id: str, broker_order_id: str, exec_id: str, symbol: str,
                    side: str, fill_qty: int, fill_price: float, fill_time: str,
                    source: str = "CALLBACK", now: Optional[datetime] = None) -> bool:
        """INSERT OR IGNORE（UNIQUE(broker_order_id, exec_id) 去重），回填 orders.filled_qty＋依 SUM 修正狀態。

        回傳 True 代表「新成交」，False 代表「重複（已忽略）」。
        """
        ts = self._now(now)
        with self._lock:
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO fills (client_order_id, broker_order_id, exec_id, symbol, "
                "side, fill_qty, fill_price, fill_time, source) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (client_order_id, broker_order_id, exec_id, symbol, side, fill_qty, fill_price, fill_time, source),
            )
            if cur.rowcount == 0:
                return False
            total = self._conn.execute(
                "SELECT SUM(fill_qty) FROM fills WHERE broker_order_id = ?", (broker_order_id,)
            ).fetchone()[0] or 0
            qty = self._conn.execute(
                "SELECT qty FROM orders WHERE client_order_id = ?", (client_order_id,)
            ).fetchone()
            status = FILLED if total >= qty["qty"] else PARTIAL_FILL
            self._conn.execute(
                "UPDATE orders SET filled_qty = ?, status = ?, updated_at = ? WHERE client_order_id = ?",
                (total, status, ts, client_order_id),
            )
            self._conn.commit()
        return True

    # ---- 部位（由 fills 重算）----

    def filled_qty(self, broker_order_id: str) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT SUM(fill_qty) FROM fills WHERE broker_order_id = ?", (broker_order_id,)
            ).fetchone()
        return row[0] or 0

    def position(self, symbol: str) -> int:
        """淨部位＝SUM(fill_qty)（BUY 為正、SELL 為負），由 fills 重算，不靠記憶體加減。"""
        with self._lock:
            row = self._conn.execute(
                "SELECT COALESCE(SUM(CASE WHEN side='BUY' THEN fill_qty ELSE -fill_qty END), 0) "
                "FROM fills WHERE symbol = ?", (symbol,)
            ).fetchone()
        return int(row[0])

    # ---- 重啟停送 ----

    def open_orders(self) -> List[Dict[str, Any]]:
        """撈未結案委託（PENDING_SUBMIT/SUBMITTED/PARTIAL_FILL/UNKNOWN）供三方核對。"""
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM orders WHERE status IN ({','.join('?' * len(OPEN_STATUSES))})",
                OPEN_STATUSES,
            ).fetchall()
        return [dict(r) for r in rows]

    def find_by_broker_order_id(self, broker_order_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM orders WHERE broker_order_id = ?", (broker_order_id,)
            ).fetchone()
        return dict(row) if row else None

    def set_mode(self, mode: str, now: Optional[datetime] = None) -> None:
        ts = self._now(now)
        with self._lock:
            self._conn.execute(
                "INSERT INTO system_state (key, value, updated_at) VALUES ('trading_mode', ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                (mode, ts),
            )
            self._conn.commit()

    def get_mode(self) -> str:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM system_state WHERE key = 'trading_mode'"
            ).fetchone()
        return row["value"] if row else "RECONCILING"
