from datetime import date, datetime

import pandas as pd

from tw_futures.broker.paper import PaperBroker
from tw_futures.constants import TAIPEI
from tw_futures.contracts import ContractSpec
from tw_futures.data.aggregator import BarAggregator
from tw_futures.data.replay import ReplaySession, bars_to_ticks, merge_ticks
from tw_futures.data.synthetic import SyntheticFeed
from tw_futures.engine.live import LiveEngine
from tw_futures.notify import Notifier
from tw_futures.risk.manager import RiskManager
from tw_futures.strategy import create_strategy

from conftest import make_config


def test_bars_to_ticks_preserves_ohlc():
    frame = pd.DataFrame(
        {
            "open": [100.0],
            "high": [105.0],
            "low": [98.0],
            "close": [103.0],
            "volume": [400.0],
        },
        index=pd.DatetimeIndex([pd.Timestamp("2026-01-05 08:46", tz=TAIPEI)], name="ts"),
    )
    spec = ContractSpec(underlying="2330", tick=1.0)
    ticks = bars_to_ticks(frame, spec)
    assert len(ticks) == 4
    assert [t.price for t in ticks] == [100.0, 105.0, 98.0, 103.0]

    agg = BarAggregator(1)
    bars = []
    for tick in ticks:
        bars.extend(agg.add("2330", tick.ts, tick.price, tick.volume))
    bars.extend(agg.flush("2330"))
    assert len(bars) == 1
    bar = bars[0]
    assert (bar.open, bar.high, bar.low, bar.close) == (100.0, 105.0, 98.0, 103.0)


def test_replay_engine_runs_to_completion(tmp_path):
    cfg = make_config()
    cfg.mode = "paper"
    spec = ContractSpec.from_symbol_config(cfg.primary_symbol)
    frame = SyntheticFeed(cfg).load(spec, date(2026, 1, 5), date(2026, 1, 5))
    ticks = merge_ticks({spec.underlying: bars_to_ticks(frame, spec)})
    assert len(ticks) == 300 * 4

    session = ReplaySession(ticks, speed=0)
    broker = PaperBroker(cfg.risk.equity, cfg.costs)
    engine = LiveEngine(
        config=cfg,
        session=session,
        strategy=create_strategy(cfg.strategy.name, cfg.strategy.params),
        risk=RiskManager(cfg.risk),
        broker=broker,
        journal=None,
        notifier=Notifier(enabled=False),
        kill_switch_path=tmp_path / "KILL_SWITCH",
    )
    session.start()
    engine.run()

    # 哨兵 None 會讓引擎正常結束，且結束前會平倉
    assert engine.specs
    assert all(p.qty == 0 for p in broker.positions.values())
    assert broker.equity > 0
