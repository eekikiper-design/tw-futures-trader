import json
import threading
import urllib.request

import pytest
from datetime import datetime, timedelta

from tw_futures.constants import TAIPEI
from tw_futures.dashboard import DashboardServer
from tw_futures.models import Fill, Side, TradeRecord
from tw_futures.quality import QualityReport
from tw_futures.storage import TradeJournal


def _get_json(url):
    with urllib.request.urlopen(url, timeout=5) as response:
        return response.status, json.loads(response.read().decode("utf-8"))


def test_dashboard_endpoints(tmp_path):
    db_path = tmp_path / "journal.sqlite"
    status_path = tmp_path / "status.json"
    log_dir = tmp_path / "logs"
    log_dir.mkdir()

    journal = TradeJournal(db_path)
    journal.start_run(
        "paper",
        {
            "mode": "paper",
            "strategy": {"name": "ma_cross", "params": {"fast": 10}},
            "risk": {"equity": 1_000_000},
        },
    )
    run_id = journal.run_id
    t0 = datetime(2026, 1, 5, 9, 0, tzinfo=TAIPEI)
    journal.log_equity(t0, 1_000_000, 0, 0, 0)
    journal.log_equity(t0 + timedelta(minutes=5), 1_010_000, 10_000, 0, 0)
    journal.log_fill(
        Fill(symbol="2330", side=Side.BUY, qty=1, price=1500, ts=t0, fee=40, tax=3)
    )
    journal.log_trade(
        TradeRecord(
            symbol="2330",
            side=Side.BUY,
            qty=1,
            entry_ts=t0,
            entry_price=1500,
            exit_ts=t0 + timedelta(minutes=5),
            exit_price=1520,
            multiplier=100,
            fees=83,
            exit_reason="take_profit",
        )
    )
    journal.log_decision(t0, "2330", "buy", True, "test signal")
    journal.log_research(
        "walkforward",
        {
            "objective": "sharpe",
            "windows": [{"index": 1, "params": {"fast": 10}}],
            "metrics": {"final_equity": 1_010_000, "trades": 1},
        },
    )
    journal.log_data_quality(
        QualityReport(
            symbol="2330", source="csv:test", rows=299, expected_bars=300,
            missing_bars=1, duplicates=0, invalid_ohlc=0, zero_volume=0,
            gaps=0, first_ts=t0.isoformat(), last_ts=t0.isoformat(),
            score=99.0, warnings=[], 
        )
    )
    journal.log_report("2026-01-05", "daily", "測試日報", "summary", "# 測試日報")
    journal.close()

    status_path.write_text(
        json.dumps(
            {
                "ts": datetime.now(tz=TAIPEI).isoformat(),
                "mode": "paper",
                "running": True,
                "equity": 1_010_000,
                "realized": 10_000,
                "unrealized": 0,
                "margin_used": 0,
                "halted": False,
                "trades": 1,
                "positions": {"2330": {"qty": 1, "avg_price": 1500}},
                "symbols": {},
                "last_event": "test",
            }
        ),
        encoding="utf-8",
    )
    (log_dir / "tw_futures_test.log").write_text("line-1\nline-2\n", encoding="utf-8")

    server = DashboardServer(
        host="127.0.0.1",
        port=0,
        db_path=db_path,
        status_path=status_path,
        log_dir=log_dir,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = server.url
    try:
        with urllib.request.urlopen(base + "/", timeout=5) as response:
            html = response.read().decode("utf-8")
        assert "tw-futures" in html

        status_code, runs = _get_json(base + "/api/runs")
        assert status_code == 200
        assert runs["runs"][0]["run_id"] == run_id

        status_code, detail = _get_json(base + f"/api/run?run_id={run_id}")
        assert status_code == 200
        assert len(detail["equity"]) == 2
        assert detail["metrics"]["trades"] == 1
        assert detail["metrics"]["total_return"] == 0.01
        assert detail["equity"][-1]["drawdown"] == 0.0
        assert detail["trades"][0]["exit_reason"] == "take_profit"
        assert detail["config"]["strategy"]["name"] == "ma_cross"
        assert detail["research"][0]["kind"] == "walkforward"
        assert detail["research"][0]["payload"]["windows"][0]["index"] == 1

        status_code, status = _get_json(base + "/api/status")
        assert status_code == 200
        assert status["status"]["running"] is True
        assert status["stale"] is False

        status_code, logs = _get_json(base + "/api/logs?lines=1")
        assert status_code == 200
        assert logs["lines"] == ["line-2"]

        status_code, health = _get_json(base + "/api/health")
        assert health["ok"] is True

        status_code, quality = _get_json(base + "/api/quality")
        assert status_code == 200
        assert quality["quality"][0]["symbol"] == "2330"
        assert quality["quality"][0]["score"] == 99.0

        status_code, reports = _get_json(base + "/api/reports")
        assert status_code == 200
        assert reports["reports"][0]["title"] == "測試日報"

        status_code, report = _get_json(base + "/api/report")
        assert status_code == 200
        assert report["report"]["content_md"] == "# 測試日報"
    finally:
        server.shutdown()


def test_dashboard_handles_missing_database(tmp_path):
    server = DashboardServer(
        host="127.0.0.1",
        port=0,
        db_path=tmp_path / "missing.sqlite",
        status_path=tmp_path / "missing_status.json",
        log_dir=tmp_path / "missing_logs",
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        _, runs = _get_json(server.url + "/api/runs")
        assert runs["runs"] == []
        _, detail = _get_json(server.url + "/api/run")
        assert detail["run"] is None
        _, status = _get_json(server.url + "/api/status")
        assert status["status"] is None and status["stale"] is True
        _, logs = _get_json(server.url + "/api/logs")
        assert logs["lines"] == []
    finally:
        server.shutdown()



def test_dashboard_rejects_non_local_binding(tmp_path):
    with pytest.raises(ValueError, match="只允許綁定本機"):
        DashboardServer(
            host="0.0.0.0",
            port=0,
            db_path=tmp_path / "journal.sqlite",
            status_path=tmp_path / "status.json",
            log_dir=tmp_path / "logs",
        )


def test_dashboard_html_contains_expected_sections(tmp_path):
    server = DashboardServer(
        host="127.0.0.1",
        port=0,
        db_path=tmp_path / "journal.sqlite",
        status_path=tmp_path / "status.json",
        log_dir=tmp_path / "logs",
    )
    try:
        html = server.index_html
        for element_id in (
            "runSelect",
            "statusBanner",
            "runInfo",
            "metrics",
            "equityChart",
            "ddChart",
            "researchPanel",
            "qualityPanel",
            "reportsPanel",
            "reportSelect",
            "tableWrap",
            "logView",
        ):
            assert f'id="{element_id}"' in html
        for endpoint in (
            "/api/runs", "/api/run", "/api/status", "/api/logs",
            "/api/quality", "/api/reports", "/api/report",
        ):
            assert endpoint in html
    finally:
        server.shutdown()
