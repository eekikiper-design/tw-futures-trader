"""本機唯讀 Web 監控面板。

設計原則：
- **只用標準庫**（http.server + sqlite3 + json），不新增依賴。
- **唯讀**：只查 SQLite 與讀取狀態檔／log，不提供任何下單/改單端點。
- **只綁 127.0.0.1**：預設不對外網開放（沒有登入機制，請勿 expose 到公網）。
- 可同時用來看：
    1. 回測/重播的歷史交易紀錄（SQLite journal）
    2. paper/live 引擎的即時狀態（data/status.json 心跳）
    3. 最近的系統訊息（logs/*.log）

用法：
    python -m tw_futures dashboard --open
    python -m tw_futures dashboard --port 8787 --db data/journal.sqlite
"""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlparse

from . import __version__
from .constants import TAIPEI
from .storage import sanitize_json

log = logging.getLogger("tw_futures.dashboard")

_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _load_index_html() -> str:
    try:
        from importlib.resources import files

        return files("tw_futures").joinpath("web/dashboard.html").read_text(encoding="utf-8")
    except Exception as exc:  # pragma: no cover - 只有打包錯誤才會發生
        log.warning("找不到 dashboard.html：%s", exc)
        return "<h1>tw-futures dashboard</h1><p>找不到 web/dashboard.html</p>"


def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    return {key: row[key] for key in row.keys()}


class DashboardServer:
    """把 API 與靜態頁面打包成一個可啟動的 HTTP server。"""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 8787,
        db_path: str | Path = "data/journal.sqlite",
        status_path: str | Path = "data/status.json",
        log_dir: str | Path = "logs",
        html: Optional[str] = None,
        allow_remote: bool = False,
    ):
        if host not in _LOCAL_HOSTS and not allow_remote:
            raise ValueError(
                f"dashboard 預設只允許綁定本機（{sorted(_LOCAL_HOSTS)}），收到 host={host!r}。"
                "若確定要開放遠端，請加 --allow-remote，並自行負責認證/防火牆。"
            )
        self.db_path = Path(db_path)
        self.status_path = Path(status_path)
        self.log_dir = Path(log_dir)
        self.index_html = html if html is not None else _load_index_html()

        self.httpd = ThreadingHTTPServer((host, port), DashboardHandler)
        self.httpd.daemon_threads = True
        self.httpd.dashboard = self  # type: ignore[attr-defined]
        self._serving = False

    # -- 生命週期 ---------------------------------------------------------
    @property
    def host(self) -> str:
        return str(self.httpd.server_address[0])

    @property
    def port(self) -> int:
        return int(self.httpd.server_address[1])

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def serve_forever(self) -> None:
        self._serving = True
        try:
            self.httpd.serve_forever(poll_interval=0.5)
        finally:
            self._serving = False

    def shutdown(self) -> None:
        # 注意：httpd.shutdown() 只有在 serve_forever() 已啟動時才會返回；
        # 若只是建立 server 還沒開始服務，直接 close（否則測試/工具會卡住）。
        try:
            if self._serving:
                self.httpd.shutdown()
        finally:
            self.httpd.server_close()

    # -- 資料存取 ---------------------------------------------------------
    def _connect(self) -> Optional[sqlite3.Connection]:
        if not self.db_path.exists():
            return None
        try:
            conn = sqlite3.connect(
                f"file:{self.db_path}?mode=ro", uri=True, timeout=2.0
            )
        except sqlite3.Error:
            return None
        conn.row_factory = sqlite3.Row
        return conn

    def api_health(self) -> Dict[str, Any]:
        return {
            "ok": True,
            "version": __version__,
            "db": str(self.db_path),
            "db_exists": self.db_path.exists(),
        }

    def api_runs(self) -> Dict[str, Any]:
        conn = self._connect()
        if conn is None:
            return {"runs": []}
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
            return {"runs": [_row_to_dict(row) for row in rows]}
        except sqlite3.Error as exc:
            return {"runs": [], "error": str(exc)}
        finally:
            conn.close()

    def api_run(self, run_id: Optional[str]) -> Dict[str, Any]:
        conn = self._connect()
        empty = {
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

            run = conn.execute(
                "SELECT * FROM runs WHERE run_id = ?", (run_id,)
            ).fetchone()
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
            # 加上回撤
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

            run_dict = _row_to_dict(run)
            config_payload: Optional[Any] = None
            raw_config = run_dict.get("config_json")
            if raw_config:
                try:
                    config_payload = json.loads(raw_config)
                except (TypeError, ValueError):
                    config_payload = raw_config  # 舊資料是純文字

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

            metrics = self._compute_metrics(equity_rows, trades)
            if not metrics and research:
                last_payload = research[-1].get("payload") or {}
                metrics = (
                    last_payload.get("metrics")
                    or last_payload.get("combined_metrics")
                    or {}
                )

            return {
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
        except sqlite3.Error as exc:
            empty["error"] = str(exc)
            return empty
        finally:
            conn.close()

    @staticmethod
    def _compute_metrics(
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

    def api_quality(self, limit: int = 20) -> Dict[str, Any]:
        conn = self._connect()
        if conn is None:
            return {"quality": []}
        try:
            rows = conn.execute(
                "SELECT * FROM data_quality ORDER BY id DESC LIMIT ?", (max(1, min(limit, 100)),)
            ).fetchall()
            quality = []
            for row in rows:
                item = _row_to_dict(row)
                try:
                    item["warnings"] = json.loads(item.get("warnings") or "[]")
                except (TypeError, json.JSONDecodeError):
                    item["warnings"] = []
                quality.append(item)
            return {"quality": quality}
        except sqlite3.Error as exc:
            return {"quality": [], "error": str(exc)}
        finally:
            conn.close()

    def api_reports(self, limit: int = 30) -> Dict[str, Any]:
        conn = self._connect()
        if conn is None:
            return {"reports": []}
        try:
            rows = conn.execute(
                "SELECT id, report_date, kind, title, summary, created_at "
                "FROM reports ORDER BY id DESC LIMIT ?",
                (max(1, min(limit, 100)),),
            ).fetchall()
            return {"reports": [_row_to_dict(row) for row in rows]}
        except sqlite3.Error as exc:
            return {"reports": [], "error": str(exc)}
        finally:
            conn.close()

    def api_report(self, report_id: Optional[int]) -> Dict[str, Any]:
        conn = self._connect()
        if conn is None:
            return {"report": None}
        try:
            if report_id is None:
                row = conn.execute("SELECT * FROM reports ORDER BY id DESC LIMIT 1").fetchone()
            else:
                row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
            return {"report": _row_to_dict(row) if row else None}
        except sqlite3.Error as exc:
            return {"report": None, "error": str(exc)}
        finally:
            conn.close()

    def api_status(self) -> Dict[str, Any]:
        if not self.status_path.exists():
            return {"status": None, "age_seconds": None, "stale": True}
        try:
            payload = json.loads(self.status_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return {"status": None, "age_seconds": None, "stale": True, "error": str(exc)}

        age = None
        try:
            ts = datetime.fromisoformat(str(payload.get("ts")))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=TAIPEI)
            age = max(0.0, (datetime.now(tz=TAIPEI) - ts).total_seconds())
        except (TypeError, ValueError):
            pass
        stale = age is None or age > 60
        return {"status": payload, "age_seconds": age, "stale": stale}

    def api_logs(self, lines: int = 200) -> Dict[str, Any]:
        lines = max(1, min(int(lines), 1000))
        if not self.log_dir.exists():
            return {"file": None, "lines": []}
        candidates = sorted(
            self.log_dir.glob("*.log"), key=lambda path: path.stat().st_mtime, reverse=True
        )
        if not candidates:
            return {"file": None, "lines": []}
        path = candidates[0]
        try:
            content = path.read_text(encoding="utf-8", errors="replace").splitlines()
            return {"file": path.name, "lines": content[-lines:]}
        except OSError as exc:
            return {"file": path.name, "lines": [], "error": str(exc)}


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "tw-futures-dashboard/" + __version__

    @property
    def dashboard(self) -> DashboardServer:
        return self.server.dashboard  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        log.debug("%s - %s", self.address_string(), fmt % args)

    # -- 回應工具 ---------------------------------------------------------
    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(
            sanitize_json(payload), ensure_ascii=False, default=str
        ).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    # -- 路由 -------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        try:
            if parsed.path in ("/", "/index.html"):
                self._send(
                    200, self.dashboard.index_html.encode("utf-8"), "text/html; charset=utf-8"
                )
                return
            if parsed.path == "/api/health":
                self._json(self.dashboard.api_health())
                return
            if parsed.path == "/api/runs":
                self._json(self.dashboard.api_runs())
                return
            if parsed.path == "/api/run":
                run_id = (query.get("run_id") or [None])[0]
                self._json(self.dashboard.api_run(run_id))
                return
            if parsed.path == "/api/status":
                self._json(self.dashboard.api_status())
                return
            if parsed.path == "/api/quality":
                try:
                    limit = int((query.get("limit") or ["20"])[0])
                except ValueError:
                    limit = 20
                self._json(self.dashboard.api_quality(limit))
                return
            if parsed.path == "/api/reports":
                try:
                    limit = int((query.get("limit") or ["30"])[0])
                except ValueError:
                    limit = 30
                self._json(self.dashboard.api_reports(limit))
                return
            if parsed.path == "/api/report":
                try:
                    report_id = int((query.get("id") or [""])[0])
                except ValueError:
                    report_id = None
                self._json(self.dashboard.api_report(report_id))
                return
            if parsed.path == "/api/logs":
                try:
                    lines = int((query.get("lines") or ["200"])[0])
                except ValueError:
                    lines = 200
                self._json(self.dashboard.api_logs(lines))
                return
            self._json({"error": "not found"}, status=404)
        except Exception as exc:  # pragma: no cover - 防禦性
            log.exception("dashboard request failed: %s", exc)
            self._json({"error": str(exc)}, status=500)
