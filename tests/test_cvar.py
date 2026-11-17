import numpy as np
import pandas as pd

from tw_futures.research.cvar import cvar_scale, historical_cvar, tail_stats


def test_cvar_positive_and_scale():
    rng = np.random.default_rng(7)
    r = pd.Series(rng.normal(0, 0.01, 300))
    c = historical_cvar(r, 60)
    assert c.dropna().gt(0).all()
    s = cvar_scale(r, 0.005, 60)
    assert s.between(0, 1).all()


def test_tail_stats():
    r = pd.Series([-0.1, -0.05, 0, 0.02, 0.01])
    s = tail_stats(r, 0.2)
    assert s["worst_day"] == -0.1
    assert s["cvar"] > 0
