"""本機唯讀 Web 監控面板。

設計原則：
- **只用標準庫**（http.server + json），不新增依賴。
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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlparse

from . import __version__
from .monitoring import SnapshotRepository
from .ops.read_model import build_read_model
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


class DashboardServer:
    """把 API 與靜態頁面打包成一個可啟動的 HTTP server。"""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 8787,
        db_path: str | Path = "data/journal.sqlite",
        status_path: str | Path = "data/status.json",
        log_dir: str | Path = "logs",
        read_model_path: str | Path = "reports/ops/read_model.json",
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
        self.read_model_path = Path(read_model_path)
        self.snapshots = SnapshotRepository(self.db_path, self.status_path, self.log_dir)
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

    def api_health(self) -> Dict[str, Any]:
        return {
            "ok": True,
            "version": __version__,
            "db": str(self.db_path),
            "db_exists": self.db_path.exists(),
        }

    def api_runs(self) -> Dict[str, Any]:
        return self.snapshots.runs()

    def api_run(self, run_id: Optional[str]) -> Dict[str, Any]:
        return self.snapshots.run(run_id)

    def api_quality(self, limit: int = 20) -> Dict[str, Any]:
        return self.snapshots.quality(limit)

    def api_reports(self, limit: int = 30) -> Dict[str, Any]:
        return self.snapshots.reports(limit)

    def api_report(self, report_id: Optional[int]) -> Dict[str, Any]:
        return self.snapshots.report(report_id)

    def api_status(self) -> Dict[str, Any]:
        return self.snapshots.status()

    def api_project(self) -> Dict[str, Any]:
        if self.read_model_path.exists():
            try:
                return json.loads(self.read_model_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return build_read_model(Path.cwd())

    def api_logs(self, lines: int = 200) -> Dict[str, Any]:
        return self.snapshots.logs(lines)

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
            if parsed.path == "/api/project":
                self._json(self.dashboard.api_project())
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
