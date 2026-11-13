from datetime import datetime, timedelta

from tw_futures.constants import TAIPEI
from tw_futures.models import Bar, Position
from tw_futures.strategy import create_strategy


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


def test_ma_cross_generates_entry_and_exit():
    closes = [100 + (0.5 if i % 2 else -0.5) for i in range(40)]
    closes += [101 + i for i in range(15)]  # 上漲
    closes += [114 - i for i in range(25)]  # 下跌
    strategy = create_strategy(
        "ma_cross",
        {"fast": 5, "slow": 15, "atr_period": 10, "atr_stop_mult": 2.0,
         "take_profit_rr": 2.0, "min_bars": 20},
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
            assert signal.take_profit_distance and signal.take_profit_distance > 0
        elif signal.action == "exit":
            position = None

    assert "buy" in actions
    assert "exit" in actions
    assert actions.index("buy") < actions.index("exit")


def test_unknown_strategy_raises():
    import pytest

    with pytest.raises(KeyError):
        create_strategy("does_not_exist", {})
