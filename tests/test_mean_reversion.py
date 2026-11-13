from datetime import datetime, timedelta

from tw_futures.constants import TAIPEI
from tw_futures.models import Bar, Position
from tw_futures.strategy import create_strategy, list_strategies, strategy_grids


def build_bars(closes):
    bars = []
    ts = datetime(2026, 1, 5, 8, 46, tzinfo=TAIPEI)
    prev = closes[0]
    for i, close in enumerate(closes):
        bars.append(
            Bar(
                symbol="2330",
                ts=ts + timedelta(minutes=i),
                open=prev,
                high=max(prev, close) + 0.5,
                low=min(prev, close) - 0.5,
                close=close,
                volume=100,
            )
        )
        prev = close
    return bars


def test_mean_reversion_buys_oversold_and_exits_at_middle():
    closes = [99.0, 101.0] * 15  # 震盪，讓標準差 > 0
    closes.append(94.0)  # 跌破下軌
    closes.extend([100.0, 101.0, 102.0, 103.0])  # 回到中軌之上

    strategy = create_strategy(
        "mean_reversion",
        {
            "period": 10,
            "num_std": 1.5,
            "atr_period": 5,
            "atr_stop_mult": 1.0,
            "min_bars": 15,
        },
    )

    position = None
    actions = []
    for bar in build_bars(closes):
        signal = strategy.on_bar(bar, position)
        if signal is None:
            continue
        actions.append(signal.action)
        if signal.action == "buy":
            position = Position(symbol="2330", qty=1, avg_price=bar.close, multiplier=100)
            assert signal.stop_distance and signal.stop_distance > 0
        elif signal.action == "exit":
            position = None

    assert "buy" in actions
    assert "exit" in actions
    assert actions.index("buy") < actions.index("exit")


def test_strategy_registry_exposes_grids():
    names = list_strategies()
    assert {"ma_cross", "mean_reversion"} <= set(names)
    grids = strategy_grids()
    assert "fast" in grids["ma_cross"]
    assert "period" in grids["mean_reversion"]
