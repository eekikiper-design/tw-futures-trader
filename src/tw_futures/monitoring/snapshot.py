"""MonitorSnapshotBuilder / SnapshotRepository（P1）。

目的：dashboard 不再直接知道 SQLite schema 或 status.json 細節。
Repository 負責資料存取；Builder 負責固定 DTO / metrics。
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..constants import TAIPEI

SNAPSHOT_SCHEMA_VERSION = 1


def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    return {key: row[key] for key in row.keys()}


class MonitorSnapshotBuilder:
    """把 journal rows 轉成 dashboard/外部監控用的固定 DTO。"""

    @staticmethod
    def build_runs(rows: List[sqlite3.Row]) -> Dict[str, Any]:
        return {
            "schema_version": SNAPSHOT_SCHEMA_VERSION,
            "runs": [_row_to_dict(row) for row in rows],
        }

    @staticmethod
    def build_run(
        run: sqlite3.Row,
        equity_rows: List[Dict[str, Any]],
        trades: List[Dict[str, Any]],
        decisions: List[Dict[str, Any]],
        orders: List[Dict[str, Any]],
        fills: List[Dict[str, Any]],
        research: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        run_dict = _row_to_dict(run)
        config_payload: Optional[Any] = None
        raw_config = run_dict.get("config_json")
        if raw_config:
            try:
                config_payload = json.loads(raw_config)
            except (TypeError, ValueError):
                config_payload = raw_config
        metrics = MonitorSnapshotBuilder.compute_metrics(equity_rows, trades)
        if not metrics and research:
            last_payload = research[-1].get("payload") or {}
            metrics = (
                last_payload.get("metrics")
                or last_payload.get("combined_metrics")
                or {}
            )
        return {
            "schema_version": SNAPSHOT_SCHEMA_VERSION,
            "run": run_dict,
            "config": config_payload,
            "research": research,
            "equity": equity_rows,
            "trades": trades,
            "decisions": decisions,
            "orders": orders,
            "fills": fills,
            "metrics": metrics,
        }

    @staticmethod
    def compute_metrics(
        equity_rows: List[Dict[str, Any]], trades: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        if not equity_rows:
            return {}
        equity = [float(row["equity"]) for row in equity_rows]
        initial = equity[0]
        final = equity[-1]
        total_return = (final / initial - 1.0) if initial else 0.0
        max_drawdown = min(
            (float(row["drawdown"]) for row in equity_rows), default=0.0
        )
        pnls = [float(row["pnl"] or 0.0) for row in trades]
        wins = [value for value in pnls if value > 0]
        losses = [value for value in pnls if value < 0]
        gross_profit = sum(wins)
        gross_loss = abs(sum(losses))
        profit_factor = (gross_profit / gross_loss) if gross_loss else None
        return {
            "initial_equity": round(initial, 2),
            "final_equity": round(final, 2),
            "total_return": round(total_return, 6),
            "max_drawdown": round(max_drawdown, 6),
            "trades": len(trades),
            "win_rate": round(len(wins) / len(pnls), 4) if pnls else 0.0,
            "profit_factor": round(profit_factor, 4) if profit_factor else None,
            "total_fees": round(sum(float(row["fees"] or 0.0) for row in trades), 2),
            "total_pnl": round(sum(pnls), 2),
            "last_ts": equity_rows[-1]["ts"],
            "last_equity": round(final, 2),
        }


class SnapshotRepository:
    def __init__(
        self,
        db_path: str | Path = "data/journal.sqlite",
        status_path: str | Path = "data/status.json",
        log_dir: str | Path = "logs",
    ):
        self.db_path = Path(db_path)
        self.status_path = Path(status_path)
        self.log_dir = Path(log_dir)
        self.builder = MonitorSnapshotBuilder()

    def _connect(self) -> Optional[sqlite3.Connection]:
        if not self.db_path.exists():
            return None
        try:
            conn = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True, timeout=2.0)
        except sqlite3.Error:
            return None
        conn.row_factory = sqlite3.Row
        return conn

    # -- runs -----------------------------------------------------------
    def runs(self) -> Dict[str, Any]:
        conn = self._connect()
        if conn is None:
            return {"schema_version": SNAPSHOT_SCHEMA_VERSION, "runs": []}
        try:
            rows = conn.execute(
                """
                SELECT r.run_id, r.started_at, r.mode,
                       (SELECT COUNT(*) FROM trades t WHERE t.run_id = r.run_id) AS trades,
                       (SELECT COUNT(*) FROM fills f WHERE f.run_id = r.run_id) AS fills,
                       (SELECT MAX(ts) FROM equity e WHERE e.run_id = r.run_id) AS last_ts,
                       (SELECT equity FROM equity e WHERE e.run_id = r.run_id
                        ORDER BY ts DESC LIMIT 1) AS final_equity,
                       (SELECT kind FROM research x WHERE x.run_id = r.run_id
                        ORDER BY x.id DESC LIMIT 1) AS research_kind
                FROM runs r
                ORDER BY r.started_at DESC
                LIMIT 100
                """
            ).fetchall()
            return self.builder.build_runs(rows)
        except sqlite3.Error as exc:
            return {"schema_version": SNAPSHOT_SCHEMA_VERSION, "runs": [], "error": str(exc)}
        finally:
            conn.close()

    def run(self, run_id: Optional[str]) -> Dict[str, Any]:
        empty = {
            "schema_version": SNAPSHOT_SCHEMA_VERSION,
            "run": None,
            "config": None,
            "research": [],
            "equity": [],
            "trades": [],
            "decisions": [],
            "orders": [],
            "fills": [],
            "metrics": {},
        }
        conn = self._connect()
        if conn is None:
            return empty
        try:
            if not run_id:
                row = conn.execute(
                    "SELECT run_id FROM runs ORDER BY started_at DESC LIMIT 1"
                ).fetchone()
                run_id = row["run_id"] if row else None
            if not run_id:
                return empty
            run = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            if run is None:
                return empty

            equity_rows = [
                _row_to_dict(row)
                for row in conn.execute(
                    "SELECT ts, equity, realized, unrealized, margin_used FROM equity "
                    "WHERE run_id = ? ORDER BY ts ASC",
                    (run_id,),
                ).fetchall()
            ]
            peak: Optional[float] = None
            for row in equity_rows:
                value = float(row["equity"])
                peak = value if peak is None else max(peak, value)
                row["drawdown"] = (value / peak - 1.0) if peak else 0.0

            trades = [
                _row_to_dict(row)
                for row in conn.execute(
                    "SELECT * FROM trades WHERE run_id = ? ORDER BY id ASC", (run_id,)
                ).fetchall()
            ]
            decisions = [
                _row_to_dict(row)
                for row in conn.execute(
                    "SELECT * FROM decisions WHERE run_id = ? ORDER BY id DESC LIMIT 400",
                    (run_id,),
                ).fetchall()
            ]
            orders = [
                _row_to_dict(row)
                for row in conn.execute(
                    "SELECT * FROM orders WHERE run_id = ? ORDER BY id ASC LIMIT 400",
                    (run_id,),
                ).fetchall()
            ]
            fills = [
                _row_to_dict(row)
                for row in conn.execute(
                    "SELECT * FROM fills WHERE run_id = ? ORDER BY id ASC", (run_id,)
                ).fetchall()
            ]
            research_rows = conn.execute(
                "SELECT kind, payload FROM research WHERE run_id = ? ORDER BY id ASC",
                (run_id,),
            ).fetchall()
            research: List[Dict[str, Any]] = []
            for row in research_rows:
                try:
                    payload = json.loads(row["payload"])
                except (TypeError, ValueError):
                    payload = None
                research.append({"kind": row["kind"], "payload": payload})

            return self.builder.build_run(run, equity_rows, trades, decisions, orders, fills, research)
        except sqlite3.Error as exc:
            empty["error"] = str(exc)
            return empty
        finally:
            conn.close()

    # -- quality / reports ---------------------------------------------
    def quality(self, limit: int = 20) -> Dict[str, Any]:
        conn = self._connect()
        if conn is None:
            return {"schema_version": SNAPSHOT_SCHEMA_VERSION, "quality": []}
        try:
            rows = conn.execute(
                "SELECT * FROM data_quality ORDER BY id DESC LIMIT ?",
                (max(1, min(limit, 100)),),
            ).fetchall()
            quality = []
            for row in rows:
                item = _row_to_dict(row)
                try:
                    item["warnings"] = json.loads(item.get("warnings") or "[]")
                except (TypeError, json.JSONDecodeError):
                    item["warnings"] = []
                quality.append(item)
            return {"schema_version": SNAPSHOT_SCHEMA_VERSION, "quality": quality}
        except sqlite3.Error as exc:
            return {"schema_version": SNAPSHOT_SCHEMA_VERSION, "quality": [], "error": str(exc)}
        finally:
            conn.close()

    def reports(self, limit: int = 30) -> Dict[str, Any]:
        conn = self._connect()
        if conn is None:
            return {"schema_version": SNAPSHOT_SCHEMA_VERSION, "reports": []}
        try:
            rows = conn.execute(
                "SELECT id, report_date, kind, title, summary, created_at "
                "FROM reports ORDER BY id DESC LIMIT ?",
                (max(1, min(limit, 100)),),
            ).fetchall()
            return {
                "schema_version": SNAPSHOT_SCHEMA_VERSION,
                "reports": [_row_to_dict(row) for row in rows],
            }
        except sqlite3.Error as exc:
            return {"schema_version": SNAPSHOT_SCHEMA_VERSION, "reports": [], "error": str(exc)}
        finally:
            conn.close()

    def report(self, report_id: Optional[int]) -> Dict[str, Any]:
        conn = self._connect()
        if conn is None:
            return {"schema_version": SNAPSHOT_SCHEMA_VERSION, "report": None}
        try:
            if report_id is None:
                row = conn.execute("SELECT * FROM reports ORDER BY id DESC LIMIT 1").fetchone()
            else:
                row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
            return {
                "schema_version": SNAPSHOT_SCHEMA_VERSION,
                "report": _row_to_dict(row) if row else None,
            }
        except sqlite3.Error as exc:
            return {"schema_version": SNAPSHOT_SCHEMA_VERSION, "report": None, "error": str(exc)}
        finally:
            conn.close()

    # -- live status / logs --------------------------------------------
    def status(self) -> Dict[str, Any]:
        if not self.status_path.exists():
            return {"schema_version": SNAPSHOT_SCHEMA_VERSION, "status": None, "age_seconds": None, "stale": True}
        try:
            payload = json.loads(self.status_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return {
                "schema_version": SNAPSHOT_SCHEMA_VERSION,
                "status": None,
                "age_seconds": None,
                "stale": True,
                "error": str(exc),
            }
        age = None
        try:
            ts = datetime.fromisoformat(str(payload.get("ts")))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=TAIPEI)
            age = max(0.0, (datetime.now(tz=TAIPEI) - ts).total_seconds())
        except (TypeError, ValueError):
            pass
        stale = age is None or age > 60
        return {
            "schema_version": SNAPSHOT_SCHEMA_VERSION,
            "status": payload,
            "age_seconds": age,
            "stale": stale,
        }

    def logs(self, lines: int = 200) -> Dict[str, Any]:
        lines = max(1, min(int(lines), 1000))
        if not self.log_dir.exists():
            return {"schema_version": SNAPSHOT_SCHEMA_VERSION, "file": None, "lines": []}
        candidates = sorted(
            self.log_dir.glob("*.log"), key=lambda path: path.stat().st_mtime, reverse=True
        )
        if not candidates:
            return {"schema_version": SNAPSHOT_SCHEMA_VERSION, "file": None, "lines": []}
        path = candidates[0]
        try:
            content = path.read_text(encoding="utf-8", errors="replace").splitlines()
            return {
                "schema_version": SNAPSHOT_SCHEMA_VERSION,
                "file": path.name,
                "lines": content[-lines:],
            }
        except OSError as exc:
            return {
                "schema_version": SNAPSHOT_SCHEMA_VERSION,
                "file": path.name,
                "lines": [],
                "error": str(exc),
            }
