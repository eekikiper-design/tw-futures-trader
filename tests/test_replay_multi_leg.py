"""新多檔回放 `replay_multi_leg.py` 的核心函式測試（取代舊 `test_liquidity_replay.py`）。"""
from scripts.replay_multi_leg import code_month, fill_overseas, walk_book


def test_code_month_txf_and_sgx():
    assert code_month("TXFA7") == "202701"
    assert code_month("TXFB7") == "202702"
    assert code_month("MTWN.2701") == "202701"
    assert code_month("TWN.2612") == "202612"


def test_walk_book_full_and_partial():
    assert walk_book([[100, 5], [101, 3]], 4) == (4, 100.0)
    # 吃多檔：5@100 + 3@101
    filled, vwap = walk_book([[100, 5], [101, 3]], 8)
    assert filled == 8 and abs(vwap - (100 * 5 + 101 * 3) / 8) < 1e-9
    # 部分成交：只有 2 口
    assert walk_book([[100, 2]], 5) == (2, 100.0)


def test_fill_overseas_buy_sell_and_slippage():
    book = {"MTWN.2701": {"bids": [[100, 5], [99, 5]], "asks": [[101, 5], [102, 5]]}}
    buy = fill_overseas(book, {"MTWN.2701": 8}, "buy")
    assert buy["filled"] == 8 and buy["ratio"] == 1.0
    assert abs(buy["vwap"] - (101 * 5 + 102 * 3) / 8) < 1e-9
    assert buy["slippage_bp"] > 0  # 吃到次檔，滑價為正
    sell = fill_overseas(book, {"MTWN.2701": 8}, "sell")
    assert sell["filled"] == 8 and abs(sell["vwap"] - (100 * 5 + 99 * 3) / 8) < 1e-9


def test_fill_overseas_missing_leg_returns_none():
    assert fill_overseas({"MTWN.2701": {"bids": [[100, 5]], "asks": [[101, 5]]}},
                         {"TWN.2701": 1, "MTWN.2701": 8}, "buy") is None
