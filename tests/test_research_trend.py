import numpy as np
import pandas as pd

from tw_futures.research.trend import (
    donchian_positions,
    ensemble_components,
    ma_positions,
    performance,
    portfolio_returns,
    tsmom_positions,
)


def frame(n=120):
    idx = pd.date_range("2026-01-01", periods=n, freq="D")
    close = pd.Series(np.linspace(100, 140, n), index=idx)
    return pd.DataFrame({"open": close, "high": close + 2, "low": close - 2, "close": close, "volume": 1000, "ret": close.pct_change().fillna(0)})


def test_signals_shapes():
    df = frame()
    assert len(donchian_positions(df)) == len(df)
    assert set(tsmom_positions(df).unique()).issubset({-1.0, 0.0, 1.0})
    assert len(ma_positions(df)) == len(df)
    assert set(ensemble_components(df)) == {"donchian_55_20", "tsmom_63", "tsmom_126", "ma_20_60"}


def test_portfolio_returns_and_performance():
    df = frame()
    pos = {"TX": pd.Series(1.0, index=df.index)}
    ret = {"TX": df["ret"]}
    net = portfolio_returns(pos, ret, target_vol=0.10, cost_bps=0)
    assert len(net) == len(df)
    assert "sharpe" in performance(net)
