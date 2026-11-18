import numpy as np
import pandas as pd

from tw_futures.research.intraday import apply_slippage, resample, trade_stats


def test_apply_slippage_direction():
    assert apply_slippage(100.0, 1, 2, 0.5) == 101.0  # 多單買貴
    assert apply_slippage(100.0, -1, 2, 0.5) == 99.0  # 空單賣低


def test_resample_5min():
    idx = pd.date_range("2026-01-05 08:45", periods=4, freq="1min")
    df = pd.DataFrame({"open": [1, 2, 3, 4], "high": [2, 3, 4, 5], "low": [0, 1, 2, 3], "close": [1.5, 2.5, 3.5, 4.5], "volume": [1, 1, 1, 1]}, index=idx)
    r = resample(df, "2min")
    assert len(r) == 3
    assert r.iloc[1]["high"] == 4  # 08:46 桶含 08:46,08:47 → max(3,4)
    assert r.iloc[1]["volume"] == 2


def test_trade_stats_empty():
    st = trade_stats([], 1_000_000)
    assert st["n"] == 0
