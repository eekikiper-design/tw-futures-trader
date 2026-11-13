import sqlite3
from datetime import date, timedelta

import pytest

from tw_futures.data.synthetic import SyntheticFeed
from tw_futures.multi_walkforward import (
    MultiWalkForward,
    log_multi_walkforward_result,
    save_multi_walkforward_outputs,
)
from tw_futures.storage import TradeJournal

from conftest import make_config


def test_multi_walkforward_combines_strategies(tmp_path):
    cfg = make_config()
    runner = MultiWalkForward(
        cfg, SyntheticFeed(cfg), objective="sharpe", min_trades=1, warmup_days=2
    )
    start = date(2026, 1, 5)
    end = start + timedelta(days=70)
    result = runner.run(
        start,
        end,
        is_days=15,
        oos_days=5,
        step_days=5,
        strategies=["ma_cross", "mean_reversion"],
        weights=[1, 1],
        grids={
            "ma_cross": {"fast": [5], "slow": [20]},
            "mean_reversion": {"period": [10], "num_std": [1.5]},
        },
    )

    assert len(result.runs) == 2
    assert result.weights == pytest.approx(
        {"ma_cross": 0.5, "mean_reversion": 0.5}
    )

    combined = result.combined_equity
    assert not combined.empty
    # 組合權益 = 各策略權益相加
    column_sum = combined[["ma_cross", "mean_reversion"]].sum(axis=1)
    assert (combined["equity"] - column_sum).abs().max() < 1e-6
    # 起始權益 = 兩策略初始權益合計（允許第一根 bar 內成交造成的小差異）
    assert combined["equity"].iloc[0] == pytest.approx(cfg.risk.equity, rel=0.05)

    assert result.correlation.shape == (2, 2)
    assert result.correlation.loc["ma_cross", "ma_cross"] == pytest.approx(1.0)
    assert len(result.strategy_metrics) == 2
    assert result.combined_metrics["trades"] == sum(
        run.result.metrics["trades"] for run in result.runs
    )

    paths = save_multi_walkforward_outputs(result, tmp_path / "cmp")
    for name, path in paths.items():
        assert path.exists(), name
    summary = (tmp_path / "cmp" / "summary.txt").read_text(encoding="utf-8")
    assert "多策略 Walk-forward" in summary
    assert (tmp_path / "cmp" / "ma_cross" / "windows.csv").exists()
    assert (tmp_path / "cmp" / "mean_reversion" / "windows.csv").exists()

    # 寫入 journal，dashboard 才看得到 compare 結果
    journal = TradeJournal(tmp_path / "cmp.sqlite")
    journal.start_run("compare", cfg.to_summary_dict())
    log_multi_walkforward_result(journal, result)
    journal.close()

    con = sqlite3.connect(tmp_path / "cmp.sqlite")
    assert con.execute("SELECT mode FROM runs").fetchone()[0] == "compare"
    assert con.execute("SELECT COUNT(*) FROM research WHERE kind='compare'").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM equity").fetchone()[0] == len(result.combined_equity)
    con.close()


def test_multi_walkforward_validates_inputs():
    cfg = make_config()
    runner = MultiWalkForward(cfg, SyntheticFeed(cfg), min_trades=1, warmup_days=1)
    start = date(2026, 1, 5)
    end = start + timedelta(days=40)

    with pytest.raises(KeyError):
        runner.run(start, end, 10, 5, 5, strategies=["no_such_strategy"])

    with pytest.raises(ValueError):
        runner.run(
            start,
            end,
            10,
            5,
            5,
            strategies=["ma_cross", "mean_reversion"],
            weights=[1.0],
        )

    with pytest.raises(ValueError):
        runner.run(
            start,
            end,
            10,
            5,
            5,
            strategies=["ma_cross", "mean_reversion"],
            weights=[1.0, -1.0],
        )
