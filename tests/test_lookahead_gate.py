"""前視 gate 的測試。"""

from tw_futures.lookahead_gate import (
    LookaheadGateError,
    causal_map,
    check,
    scan_source,
)


def test_detect_negative_shift():
    v = scan_source("s = df.close.shift(-1)")
    assert any(x.rule == "NEGATIVE_SHIFT" for x in v)


def test_detect_idxmin():
    v = scan_source("low = morning['low'].idxmin()")
    assert any(x.rule == "IDX_EXTREMUM" for x in v)


def test_detect_windowed_extremum():
    v = scan_source("lo = df.low.rolling(20).min()")
    assert any(x.rule == "WINDOWED_EXTREMUM" for x in v)


def test_clean_code_passes():
    v = scan_source("s = df.close.rolling(20).mean().shift(1)")
    assert v == []


def test_causal_map_only_sees_past():
    seen = []
    def fn(window):
        seen.append(len(window))
        return window[-1] * 2  # 只能存取當下
    bars = [1, 2, 3, 4, 5]
    out = causal_map(fn, bars)
    assert out == [2, 4, 6, 8, 10]
    assert seen == [1, 2, 3, 4, 5]  # 每次只看 <= i


def test_causal_map_future_index_raises():
    def fn(window):
        return window[5]  # 企圖抓未來
    try:
        causal_map(fn, [1, 2, 3])
        raised = False
    except IndexError:
        raised = True
    assert raised


def test_check_buggy_strategy_fails():
    src = "entry = g['low'].idxmin()\nret = g.close.shift(-1)"
    report = check(src)
    assert not report.passed
    assert len(report.violations) >= 2
