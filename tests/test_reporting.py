from datetime import datetime

from tw_futures.constants import TAIPEI
from tw_futures.models import Side, TradeRecord
from tw_futures.reporting import generate_daily_report
from tw_futures.storage import TradeJournal


def test_generate_daily_report(tmp_path):
    journal_path = tmp_path / "journal.sqlite"
    journal = TradeJournal(journal_path)
    journal.start_run("backtest", {"test": True})
    journal.log_equity(datetime(2026, 1, 5, 13, 30, tzinfo=TAIPEI), 1_000_000, 0, 0, 0)
    trade = TradeRecord(
        symbol="2330",
        side=Side.BUY,
        qty=1,
        entry_ts=datetime(2026, 1, 5, 9, 0, tzinfo=TAIPEI),
        entry_price=100.0,
        exit_ts=datetime(2026, 1, 5, 10, 0, tzinfo=TAIPEI),
        exit_price=101.0,
        multiplier=100,
        fees=40,
    )
    journal.log_trade(trade)
    journal.close()

    output = tmp_path / "daily"
    result = generate_daily_report(journal_path, "2026-01-05", output)
    assert result["trades"] == 1
    assert result["net_pnl"] == 60.0
    assert (output / "2026-01-05.md").exists()
    assert "交易日報 2026-01-05" in result["content"]
    assert "2330" in result["content"]
