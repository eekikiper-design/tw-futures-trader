from datetime import date

from scripts.finmind_market import monthly_contract, third_wednesday


def test_third_wednesday():
    assert third_wednesday(2018, 1) == date(2018, 1, 17)
    assert third_wednesday(2020, 3) == date(2020, 3, 18)


def test_monthly_contract_parsing():
    assert monthly_contract("201801") == (date(2018, 1, 17), "2018-01")
    assert monthly_contract("201801W1") is None
    assert monthly_contract("bad") is None
