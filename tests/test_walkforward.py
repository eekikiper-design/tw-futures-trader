import sqlite3
from datetime import date, timedelta

import pandas as pd
import pytest

from tw_futures.broker.paper import PaperBroker
from tw_futures.contracts import ContractSpec
from tw_futures.data.synthetic import SyntheticFeed
from tw_futures.engine.backtest import BacktestEngine
from tw_futures.risk.manager import RiskManager
from tw_futures.strategy import create_strategy
from tw_futures.storage import TradeJournal
from tw_futures.walkforward import (
    SlicedFeed,
    WalkForward,
    expand_grid,
    iter_windows,
    log_walkforward_result,
    save_walkforward_outputs,
    score_metrics,
)

from conftest import make_config


def test_iter_windows_rolling():
    windows = list(iter_windows(20, 8, 4, 4))
    assert windows == [(0, 8, 12), (4, 12, 16), (8, 16, 20)]
    # OOS 區間不與 IS 重疊
    for is_start, is_end, oos_end in windows:
        assert is_end <= oos_end


def test_iter_windows_anchored():
    windows = list(iter_windows(20, 8, 4, 4, anchored=True))
    assert windows == [(0, 8, 12), (0, 12, 16), (0, 16, 20)]


def test_expand_grid():
    combos = expand_grid({"fast": [5, 10], "slow": [20, 30]}, {"atr_period": 14})
    assert len(combos) == 4
    assert all(combo["atr_period"] == 14 for combo in combos)
    assert {combo["fast"] for combo in combos} == {5, 10}
    assert expand_grid({}, {"a": 1}) == [{"a": 1}]


def test_score_metrics_handles_missing_and_inf():
    assert score_metrics({"sharpe": 1.5}, "sharpe") == 1.5
    assert score_metrics({}, "sharpe") == float("-inf")
    assert score_metrics({"sharpe": float("nan")}, "sharpe") == float("-inf")
    assert score_metrics(
        {"initial_equity": 100.0, "final_equity": 130.0}, "net_profit"
    ) == pytest.approx(30.0)


def test_sliced_feed_filters_by_date():
    cfg = make_config()
    spec = ContractSpec.from_symbol_config(cfg.primary_symbol)
    frame = SyntheticFeed(cfg).load(spec, date(2026, 1, 5), date(2026, 1, 9))
    feed = SlicedFeed({spec.underlying: frame})
    sliced = feed.load(spec, date(2026, 1, 6), date(2026, 1, 7))
    assert not sliced.empty
    assert sliced.index.date.min() >= date(2026, 1, 6)
    assert sliced.index.date.max() <= date(2026, 1, 7)


def test_warmup_does_not_trade_before_start():
    cfg = make_config()
    cfg.strategy.params = {
        "fast": 3,
        "slow": 8,
        "atr_period": 5,
        "atr_stop_mult": 2.0,
        "take_profit_rr": 2.0,
        "min_bars": 10,
    }
    spec = ContractSpec.from_symbol_config(cfg.primary_symbol)
    broker = PaperBroker(cfg.risk.equity, cfg.costs)
    engine = BacktestEngine(
        cfg,
        SyntheticFeed(cfg),
        create_strategy("ma_cross", cfg.strategy.params),
        RiskManager(cfg.risk),
        broker,
    )
    start = date(2026, 1, 8)
    result = engine.run(start, date(2026, 1, 14), warmup_start=date(2026, 1, 5))

    assert not result.equity_curve.empty
    assert result.equity_curve.index.min().date() >= start
    assert all(t.entry_ts.date() >= start for t in result.trades)
    assert len(result.trades) >= 1


def test_walkforward_end_to_end(tmp_path):
    cfg = make_config()
    runner = WalkForward(
        cfg,
        SyntheticFeed(cfg),
        objective="sharpe",
        min_trades=1,
        warmup_days=2,
    )
    start = date(2026, 1, 5)
    end = start + timedelta(days=90)
    result = runner.run(
        start,
        end,
        is_days=20,
        oos_days=5,
        step_days=5,
        grid={"fast": [5, 10], "slow": [10, 20]},
    )

    assert len(result.windows) >= 2
    for window in result.windows:
        assert window.is_end < window.oos_start  # 樣本外不與樣本內重疊
    assert not result.oos_equity.empty
    assert result.oos_equity.index.min().date() >= result.windows[0].oos_start
    assert result.metrics["trades"] == len(result.oos_trades)
    assert result.metrics["final_equity"] == pytest.approx(
        result.windows[-1].oos_metrics["final_equity"]
    )
    assert result.walk_forward_efficiency is None or isinstance(
        result.walk_forward_efficiency, float
    )

    paths = save_walkforward_outputs(result, tmp_path / "wf")
    for name, path in paths.items():
        assert path.exists(), name
    assert "Walk-forward" in (tmp_path / "wf" / "summary.txt").read_text(encoding="utf-8")

    # 寫入 journal，dashboard 才看得到 WF 結果
    journal = TradeJournal(tmp_path / "wf.sqlite")
    journal.start_run("walkforward", cfg.to_summary_dict())
    log_walkforward_result(journal, result)
    journal.close()

    con = sqlite3.connect(tmp_path / "wf.sqlite")
    assert con.execute("SELECT mode FROM runs").fetchone()[0] == "walkforward"
    assert con.execute("SELECT COUNT(*) FROM research WHERE kind='walkforward'").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM equity").fetchone()[0] == len(result.oos_equity)
    assert con.execute("SELECT COUNT(*) FROM trades").fetchone()[0] == len(result.oos_trades)
    con.close()


def test_walkforward_rejects_overlapping_oos_windows():
    cfg = make_config()
    runner = WalkForward(cfg, SyntheticFeed(cfg), min_trades=1, warmup_days=1)
    with pytest.raises(ValueError, match="step_days"):
        runner.run(
            date(2026, 1, 5),
            date(2026, 3, 5),
            is_days=10,
            oos_days=5,
            step_days=2,
            grid={"fast": [5]},
        )
