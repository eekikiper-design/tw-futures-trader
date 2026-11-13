from datetime import date

import pytest

from tw_futures.broker.paper import PaperBroker
from tw_futures.data.synthetic import SyntheticFeed
from tw_futures.engine.backtest import BacktestEngine, save_backtest_outputs
from tw_futures.risk.manager import RiskManager
from tw_futures.strategy import create_strategy

from conftest import make_config


def run_engine():
    cfg = make_config()
    broker = PaperBroker(cfg.risk.equity, cfg.costs)
    engine = BacktestEngine(
        config=cfg,
        feed=SyntheticFeed(cfg),
        strategy=create_strategy(cfg.strategy.name, cfg.strategy.params),
        risk=RiskManager(cfg.risk),
        broker=broker,
    )
    result = engine.run(date(2026, 1, 5), date(2026, 1, 23))
    return cfg, broker, result


def test_backtest_runs_and_equity_is_consistent():
    cfg, broker, result = run_engine()

    assert not result.equity_curve.empty
    assert result.metrics["trades"] >= 1
    # 收盤強制平倉 → 結束時應為空手
    assert all(p.qty == 0 for p in broker.positions.values())

    # 空手時：期末權益 = 初始權益 + 所有交易淨損益
    total_net = sum(t.net_pnl for t in result.trades)
    assert result.metrics["final_equity"] == pytest.approx(
        cfg.risk.equity + total_net, rel=1e-6
    )

    # 每筆交易都應有成本，且口數為正
    assert all(t.qty > 0 and t.fees > 0 for t in result.trades)
    assert result.metrics["max_drawdown"] <= 0
    assert result.equity_curve["equity"].iloc[0] == pytest.approx(cfg.risk.equity)


def test_backtest_writes_reports(tmp_path):
    _, _, result = run_engine()
    paths = save_backtest_outputs(result, tmp_path / "out")
    for path in paths.values():
        assert path.exists()
    metrics_text = (tmp_path / "out" / "metrics.json").read_text(encoding="utf-8")
    assert "final_equity" in metrics_text
