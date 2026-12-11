#!/usr/bin/env python3
"""K 線圖本機伺服器（唯讀）。

    python tools/live_chart/server.py            # http://127.0.0.1:8790
    python tools/live_chart/server.py --port 8791

只讀 data/live/*.json（由 feed.py 產生），不連行情、不下單。
"""

from __future__ import annotations

import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[2]
LIVE_DIR = ROOT / "data" / "live"
HERE = Path(__file__).resolve().parent

NO_CACHE = {
    "Cache-Control": "no-store, no-cache, must-revalidate",
    "Pragma": "no-cache",
}


class Handler(BaseHTTPRequestHandler):
    server_version = "live_chart/0.1"

    def log_message(self, fmt: str, *args) -> None:  # 安靜一點
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in NO_CACHE.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, payload: dict) -> None:
        self._send(code, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path

        if path in ("/", "/index.html"):
            html = (HERE / "index.html").read_text(encoding="utf-8")
            self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
            return

        if path == "/api/symbols":
            items = []
            for p in sorted(LIVE_DIR.glob("*_1m.json")):
                try:
                    meta = json.loads(p.read_text(encoding="utf-8"))
                    items.append(
                        {
                            "symbol": meta.get("symbol", p.stem),
                            "source": meta.get("source"),
                            "count": meta.get("count"),
                            "updated": meta.get("updated"),
                        }
                    )
                except (OSError, json.JSONDecodeError):
                    continue
            self._json(200, {"symbols": items})
            return

        if path == "/api/bars":
            qs = parse_qs(parsed.query)
            symbol = (qs.get("symbol") or [""])[0]
            if not symbol:
                self._json(400, {"error": "缺少 symbol 參數"})
                return
            target = LIVE_DIR / f"{symbol.replace('/', '_')}_1m.json"
            if not target.exists():
                self._json(404, {"error": f"尚無資料：{target.name}", "hint": "先跑 feed.py"})
                return
            try:
                body = target.read_bytes()
            except OSError as exc:
                self._json(500, {"error": str(exc)})
                return
            self._send(200, body, "application/json; charset=utf-8")
            return

        if path == "/api/health":
            self._json(200, {"ok": True, "live_dir": str(LIVE_DIR), "files": len(list(LIVE_DIR.glob("*.json")))})
            return

        self._json(404, {"error": "not found"})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8790)
    args = ap.parse_args()

    LIVE_DIR.mkdir(parents=True, exist_ok=True)
    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"K 線伺服器：http://{args.host}:{args.port}  （讀 {LIVE_DIR}）")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
