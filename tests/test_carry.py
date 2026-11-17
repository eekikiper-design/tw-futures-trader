import pandas as pd

from tw_futures.research.carry import carry_position, roll_yield


def test_roll_yield_backwardation():
    term = pd.DataFrame({
        "date": pd.to_datetime(["2026-01-05", "2026-01-05", "2026-01-06", "2026-01-06"]),
        "expiry": pd.to_datetime(["2026-01-21", "2026-02-18", "2026-01-21", "2026-02-18"]),
        "close": [100.0, 99.0, 101.0, 100.0],
    })
    roll = roll_yield(term)
    assert roll.iloc[0] > 0
    assert len(roll) == 2


def test_carry_position_flat_without_data():
    term = pd.DataFrame({"date": pd.to_datetime(["2026-01-05"]), "expiry": pd.to_datetime(["2026-01-21"]), "close": [100.0]})
    ret = pd.Series([0.0], index=pd.to_datetime(["2026-01-05"]))
    pos = carry_position(term, ret)
    assert float(pos.abs().sum()) == 0.0
