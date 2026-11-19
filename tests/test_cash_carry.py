import pandas as pd

from tw_futures.research.cash_carry import CashCarryConfig, CashCarryEngine


def _frame():
    return pd.DataFrame([
        {"date": pd.Timestamp("2026-01-05"), "symbol": "2330", "expiry": pd.Timestamp("2026-01-21"),
         "front_close": 1200.0, "spot": 1180.0, "basis_pct": 0.017},
        {"date": pd.Timestamp("2026-01-05"), "symbol": "2317", "expiry": pd.Timestamp("2026-01-21"),
         "front_close": 120.0, "spot": 119.0, "basis_pct": 0.008},
    ])


def test_scan_window_and_threshold():
    cfg = CashCarryConfig(capital=5_000_000, threshold=0.01, window_days=40)
    eng = CashCarryEngine(cfg, {"2330": 0.135, "2317": 0.135})
    cands = eng.candidates(pd.Timestamp("2026-01-05").date(), _frame())
    # 只有 2330 basis 1.7% > 1.0%；2317 0.8% 不合格
    assert list(cands.symbol) == ["2330"]


def test_enter_holds_capital_and_settle():
    cfg = CashCarryConfig(capital=5_000_000, threshold=0.01)
    eng = CashCarryEngine(cfg, {"2330": 0.135})
    row = _frame().iloc[0]
    p = eng.enter(pd.Timestamp("2026-01-05").date(), row)
    assert p is not None
    cap = 2000 * 1180.0 * (1 + 0.135 + 0.30)
    assert abs(eng.cash - (5_000_000 - cap)) < 1
    # 到期結算
    trades = eng.settle(pd.Timestamp("2026-01-21").date())
    assert len(trades) == 1
    assert eng.cash == 5_000_000  # 資金回補
    assert eng.open == {}


def test_no_double_entry_same_symbol():
    cfg = CashCarryConfig(capital=10_000_000, threshold=0.01)
    eng = CashCarryEngine(cfg, {"2330": 0.135})
    row = _frame().iloc[0]
    eng.enter(pd.Timestamp("2026-01-05").date(), row)
    p2 = eng.enter(pd.Timestamp("2026-01-05").date(), row)
    assert p2 is None  # 同 symbol 不重複進場
