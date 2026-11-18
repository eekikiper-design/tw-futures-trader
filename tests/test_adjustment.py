import pandas as pd

from tw_futures.adjustment import adjustment_dates, back_adjust


def test_back_adjust_removes_gap():
    idx = pd.to_datetime(["2026-09-15", "2026-09-16", "2026-09-17"])
    df = pd.DataFrame({
        "open": [100, 90, 91], "high": [102, 92, 93], "low": [99, 89, 90],
        "close": [100, 90, 91], "adj_close": [100, 90, 91],
    }, index=idx)
    out = back_adjust(df, [pd.Timestamp("2026-09-16")])
    assert out.loc["2026-09-15", "close"] == 90.0
    assert out.loc["2026-09-16", "close"] == 90.0


def test_adjustment_dates_mapping(tmp_path):
    p = tmp_path / "contract_adj.csv"
    p.write_text("contract,stock_name,stock_id,cash_dividend,stock_dividend,corporate_action,adjustment_date\nCD,台積電,2330,7.0,0,除息,20260916\nQF,小型台積電,2330,7.0,0,除息,20260916\n", encoding="utf-8")
    dates = adjustment_dates("2330", "CDF", path=p)
    assert len(dates) == 1
    assert dates[0] == pd.Timestamp("2026-09-16")
