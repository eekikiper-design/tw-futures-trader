from tw_futures.costs import load_fee_schedule, per_side_fee_twd


def test_load_and_per_side(tmp_path):
    p = tmp_path / "fee_schedule.csv"
    p.write_text("Contract,transaction_fee,clearing_fee,settlement_fee,transaction_tax_rate\nTX,12.0,8.0,8.0,2e-05\n", encoding="utf-8")
    fees = load_fee_schedule(p)
    assert fees["TX"]["clearing_fee"] == 8.0
    r = per_side_fee_twd("TX", 10_000_000, 50, path=p)
    assert r["exchange_clearing_twd"] == 20.0
    assert r["tax_twd"] == 200.0


def test_missing_schedule_fallback(tmp_path):
    r = per_side_fee_twd("ZZ", 10_000_000, 40, path=tmp_path / "missing.csv")
    assert r["tax_twd"] == 200.0
    assert r["exchange_clearing_twd"] == 0.0
