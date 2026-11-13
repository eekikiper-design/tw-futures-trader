import json
from datetime import datetime, timedelta

from tw_futures.constants import TAIPEI
from tw_futures.models import Fill, Side, TradeRecord
from tw_futures.monitoring import SNAPSHOT_SCHEMA_VERSION, SnapshotRepository
from tw_futures.quality import QualityReport
from tw_futures.storage import TradeJournal


def _seed(tmp_path):
    db_path = tmp_path / "journal.sqlite"
    status_path = tmp_path / "status.json"
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    journal = TradeJournal(db_path)
    journal.start_run("paper", {"mode": "paper", "strategy": {"name": "ma_cross"}})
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
                "positions": {"2330": {"qty": 1}},
            }
        ),
        encoding="utf-8",
    )
    (log_dir / "tw_futures_test.log").write_text("line-1\nline-2\n", encoding="utf-8")
    return SnapshotRepository(db_path, status_path, log_dir), run_id


def test_snapshot_repository_run_and_lists(tmp_path):
    repo, run_id = _seed(tmp_path)
    runs = repo.runs()
    assert runs["schema_version"] == SNAPSHOT_SCHEMA_VERSION
    assert runs["runs"][0]["run_id"] == run_id

    detail = repo.run(run_id)
    assert detail["schema_version"] == SNAPSHOT_SCHEMA_VERSION
    assert detail["config"]["strategy"]["name"] == "ma_cross"
    assert len(detail["equity"]) == 2
    assert detail["metrics"]["trades"] == 1
    assert detail["metrics"]["total_return"] == 0.01
    assert detail["trades"][0]["exit_reason"] == "take_profit"

    quality = repo.quality()
    assert quality["quality"][0]["score"] == 99.0
    assert quality["quality"][0]["warnings"] == []

    reports = repo.reports()
    assert reports["reports"][0]["title"] == "測試日報"
    report = repo.report(reports["reports"][0]["id"])
    assert report["report"]["content_md"].startswith("# 測試日報")


def test_snapshot_repository_status_and_logs(tmp_path):
    repo, _ = _seed(tmp_path)
    status = repo.status()
    assert status["status"]["running"] is True
    assert status["stale"] is False
    logs = repo.logs()
    assert logs["file"] == "tw_futures_test.log"
    assert logs["lines"] == ["line-1", "line-2"]


def test_snapshot_repository_missing_database(tmp_path):
    repo = SnapshotRepository(
        tmp_path / "missing.sqlite", tmp_path / "missing.json", tmp_path / "logs"
    )
    assert repo.runs()["runs"] == []
    assert repo.run(None)["run"] is None
    assert repo.quality()["quality"] == []
    assert repo.status()["status"] is None
