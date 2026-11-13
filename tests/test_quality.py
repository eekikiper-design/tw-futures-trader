import pandas as pd

from tw_futures.quality import check_bars


def make_frame(rows=300):
    index = pd.date_range("2026-01-05 08:46", periods=rows, freq="1min", tz="Asia/Taipei")
    return pd.DataFrame(
        {
            "open": 100.0,
            "high": 101.0,
            "low": 99.0,
            "close": 100.0,
            "volume": 100.0,
        },
        index=index,
    )


def test_clean_data_high_score():
    report = check_bars(make_frame(), "2330")
    assert report.rows == 300
    assert report.missing_bars == 0
    assert report.score == 100.0
    assert not report.warnings


def test_quality_detects_duplicates_gaps_and_bad_bars():
    frame = make_frame()
    frame = pd.concat([frame, frame.iloc[:5]])
    frame = frame.drop(frame.index[100:110])
    frame.iloc[20, frame.columns.get_loc("high")] = 90.0
    frame.iloc[30, frame.columns.get_loc("volume")] = 0.0
    report = check_bars(frame.sort_index(), "2330")
    assert report.duplicates > 0
    assert report.gaps > 0
    assert report.invalid_ohlc > 0
    assert report.zero_volume > 0
    assert report.score < 100
    assert report.warnings
