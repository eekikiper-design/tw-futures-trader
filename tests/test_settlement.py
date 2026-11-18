from tw_futures.settlement import check_continuous, settlement_price


def test_settlement_lookup(tmp_path):
    p = tmp_path / "s.csv"
    p.write_text("date,contract,contract_name,delivery_month,settlement_price\n20261021,CDF,台積電期貨,202610,2405.59\n", encoding="utf-8")
    assert settlement_price("CDF", "202610", path=p) == 2405.59
    assert settlement_price("CDF", "202612", path=p) is None


def test_check_continuous(tmp_path):
    cont = tmp_path / "cont"; cont.mkdir()
    (cont / "2330.csv").write_text("date,symbol,contract,open,high,low,close,adj_close,volume,oi,expiry\n2026-10-20,2330,CDF,2500,2510,2490,2500,2500,1,1,2026-10-21\n", encoding="utf-8")
    s = tmp_path / "s.csv"
    s.write_text("date,contract,contract_name,delivery_month,settlement_price\n20261021,CDF,台積電期貨,202610,2405.59\n", encoding="utf-8")
    frame, summary = check_continuous(cont, s, tolerance=0.005)
    assert summary["checked"] == 1
    assert summary["mismatched"] == 1
