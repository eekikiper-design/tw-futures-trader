"""SQLite 交易日誌（稽核用）。

依先前規劃，交易系統至少要有：
- who / what / when / why：策略訊號、風控決策、委託、成交、損益。
- 可回溯：每次執行有 run_id，所有紀錄都掛在該 run 下。

預設寫入 data/journal.sqlite；可用 `python -m tw_futures backtest --journal ...` 指定。
"""

from __future__ import annotations

import json
import math
import sqlite3
import threading
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .constants import TAIPEI
from .models import Fill, Order, TradeRecord


_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    mode TEXT,
    config_json TEXT
);
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    ts TEXT NOT NULL,
    symbol TEXT,
    action TEXT,
    approved INTEGER,
    reason TEXT,
    details TEXT
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    ts TEXT,
    symbol TEXT,
    side TEXT,
    qty INTEGER,
    order_type TEXT,
    price REAL,
    status TEXT,
    reason TEXT,
    broker_order_id TEXT
);
CREATE TABLE IF NOT EXISTS fills (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    ts TEXT,
    symbol TEXT,
    side TEXT,
    qty INTEGER,
    price REAL,
    fee REAL,
    tax REAL,
    reason TEXT
);
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    symbol TEXT,
    side TEXT,
    qty INTEGER,
    entry_ts TEXT,
    entry_price REAL,
    exit_ts TEXT,
    exit_price REAL,
    pnl REAL,
    fees REAL,
    exit_reason TEXT
);
CREATE TABLE IF NOT EXISTS equity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    ts TEXT,
    equity REAL,
    realized REAL,
    unrealized REAL,
    margin_used REAL
);
CREATE TABLE IF NOT EXISTS research (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS data_quality (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT,
    symbol TEXT NOT NULL,
    source TEXT,
    first_ts TEXT,
    last_ts TEXT,
    rows INTEGER,
    expected_bars INTEGER,
    missing_bars INTEGER,
    duplicates INTEGER,
    invalid_ohlc INTEGER,
    zero_volume INTEGER,
    gaps INTEGER,
    score REAL,
    warnings TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_date TEXT NOT NULL,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT,
    content_md TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def _iso(ts: Optional[datetime]) -> Optional[str]:
    return ts.isoformat() if ts is not None else None


def sanitize_json(value: Any) -> Any:
    """把 NaN / inf / date / Path 轉成 JSON 友善格式。

    為什麼需要：dashboard 的 JSON 會直接被 JS `JSON.parse` 解析，
    NaN / Infinity 會讓瀏覽器端解析失敗。
    """
    if isinstance(value, float):
        return None if (math.isnan(value) or math.isinf(value)) else value
    if isinstance(value, dict):
        return {str(key): sanitize_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitize_json(item) for item in value]
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    return value


class TradeJournal:
    def __init__(self, path: str | Path = "data/journal.sqlite", run_id: Optional[str] = None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id or uuid.uuid4().hex[:12]
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    # -- 生命週期 ---------------------------------------------------------
    def start_run(self, mode: str, config_summary: Dict[str, Any] | str) -> str:
        if not isinstance(config_summary, str):
            config_summary = json.dumps(config_summary, ensure_ascii=False, default=str)
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO runs (run_id, started_at, mode, config_json) VALUES (?,?,?,?)",
                (self.run_id, datetime.now(tz=TAIPEI).isoformat(), mode, config_summary),
            )
            self._conn.commit()
        return self.run_id

    def close(self) -> None:
        with self._lock:
            if self._conn is None:
                return
            self._conn.commit()
            self._conn.close()
            self._conn = None

    def __enter__(self) -> "TradeJournal":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- 寫入 -------------------------------------------------------------
    def log_decision(
        self,
        ts: datetime,
        symbol: str,
        action: str,
        approved: bool,
        reason: str,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        payload = json.dumps(details or {}, ensure_ascii=False, default=str)
        with self._lock:
            self._conn.execute(
                "INSERT INTO decisions (run_id, ts, symbol, action, approved, reason, details)"
                " VALUES (?,?,?,?,?,?,?)",
                (self.run_id, _iso(ts), symbol, action, int(bool(approved)), reason, payload),
            )
            self._conn.commit()

    def log_order(self, order: Order, ts: Optional[datetime] = None) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO orders (run_id, ts, symbol, side, qty, order_type, price, status, reason, broker_order_id)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    self.run_id,
                    _iso(ts or order.created_ts),
                    order.symbol,
                    order.side.value,
                    order.qty,
                    order.order_type.value,
                    order.price,
                    order.status.value,
                    order.reason,
                    order.broker_order_id,
                ),
            )
            self._conn.commit()

    def log_fill(self, fill: Fill) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO fills (run_id, ts, symbol, side, qty, price, fee, tax, reason)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    self.run_id,
                    _iso(fill.ts),
                    fill.symbol,
                    fill.side.value,
                    fill.qty,
                    fill.price,
                    fill.fee,
                    fill.tax,
                    fill.reason,
                ),
            )
            self._conn.commit()

    def log_trade(self, trade: TradeRecord) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO trades (run_id, symbol, side, qty, entry_ts, entry_price, exit_ts, exit_price, pnl, fees, exit_reason)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    self.run_id,
                    trade.symbol,
                    trade.side.value,
                    trade.qty,
                    _iso(trade.entry_ts),
                    trade.entry_price,
                    _iso(trade.exit_ts),
                    trade.exit_price,
                    trade.net_pnl,
                    trade.fees,
                    trade.exit_reason,
                ),
            )
            self._conn.commit()

    def log_research(self, kind: str, payload: Dict[str, Any]) -> None:
        """記錄 walk-forward / 多策略比較等研究結果（JSON）。"""
        encoded = json.dumps(sanitize_json(payload), ensure_ascii=False)
        with self._lock:
            self._conn.execute(
                "INSERT INTO research (run_id, kind, payload) VALUES (?,?,?)",
                (self.run_id, str(kind), encoded),
            )
            self._conn.commit()

    def log_data_quality(self, report: Any, run_id: Optional[str] = None) -> None:
        payload = report.to_dict() if hasattr(report, "to_dict") else dict(report)
        with self._lock, self._conn:
            self._conn.execute(
                """INSERT INTO data_quality
                   (run_id, symbol, source, first_ts, last_ts, rows, expected_bars,
                    missing_bars, duplicates, invalid_ohlc, zero_volume, gaps, score,
                    warnings, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    run_id,
                    payload.get("symbol"),
                    payload.get("source"),
                    payload.get("first_ts"),
                    payload.get("last_ts"),
                    payload.get("rows"),
                    payload.get("expected_bars"),
                    payload.get("missing_bars"),
                    payload.get("duplicates"),
                    payload.get("invalid_ohlc"),
                    payload.get("zero_volume"),
                    payload.get("gaps"),
                    payload.get("score"),
                    json.dumps(payload.get("warnings") or [], ensure_ascii=False),
                    datetime.now(tz=TAIPEI).isoformat(),
                ),
            )

    def log_report(
        self,
        report_date: str,
        kind: str,
        title: str,
        summary: str,
        content_md: str,
    ) -> int:
        with self._lock, self._conn:
            cursor = self._conn.execute(
                """INSERT INTO reports
                   (report_date, kind, title, summary, content_md, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (report_date, kind, title, summary, content_md, datetime.now(tz=TAIPEI).isoformat()),
            )
            return int(cursor.lastrowid)

    def log_equity(self, ts: datetime, equity: float, realized: float, unrealized: float, margin_used: float) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO equity (run_id, ts, equity, realized, unrealized, margin_used)"
                " VALUES (?,?,?,?,?,?)",
                (self.run_id, _iso(ts), equity, realized, unrealized, margin_used),
            )
            self._conn.commit()

    # -- 查詢 -------------------------------------------------------------
    def trades(self, run_id: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock:
            cursor = self._conn.execute(
                "SELECT * FROM trades WHERE run_id = ? ORDER BY id", (run_id or self.run_id,)
            )
            return [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]
