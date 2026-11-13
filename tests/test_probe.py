from tw_futures.probe import format_probe, _mask


def test_mask_hides_sensitive_value():
    assert _mask("9A9L0938933") == "9A9L*******"
    assert _mask("abc") == "***"
    assert _mask("") == "(空)"


def test_format_probe_contains_conclusion():
    report = {
        "simulation": True,
        "accounts": [
            {
                "type": "StockAccount",
                "broker": "9A9L",
                "account": "0938***",
                "signed": True,
            }
        ],
        "has_stock_account": True,
        "has_futures_account": False,
        "checks": {
            "stock_kbars": {"ok": True, "rows": 300, "last": "2026-11-12 13:30"},
            "futures_kbars": {"ok": False, "error": "permission denied"},
        },
        "usage": {"connections": 1, "bytes": 1024, "remaining_bytes": 999},
    }
    text = format_probe(report)
    assert "Shioaji 唯讀檢查" in text
    assert "期貨帳戶：沒有" in text
    assert "個股 1 分 K" in text
    assert "期貨 1 分 K" in text
    assert "個股資料可讀、期貨資料不可讀" in text
