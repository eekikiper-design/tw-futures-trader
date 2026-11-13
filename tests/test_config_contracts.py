from datetime import date, timedelta

import pytest

from tw_futures.config import Config, ConfigError
from tw_futures.constants import tick_size
from tw_futures.contracts import ContractSpec

from conftest import make_config


def test_tick_size_follows_taifex_table():
    assert tick_size(9.99) == 0.01
    assert tick_size(10) == 0.05
    assert tick_size(49.99) == 0.05
    assert tick_size(50) == 0.1
    assert tick_size(99.9) == 0.1
    assert tick_size(100) == 0.5
    assert tick_size(499.9) == 0.5
    assert tick_size(500) == 1.0
    assert tick_size(2499) == 1.0
    assert tick_size(2500) == 5.0
    # ETF 不同
    assert tick_size(10, instrument="etf") == 0.01
    assert tick_size(50, instrument="etf") == 0.05


def test_contract_margin_and_pnl():
    spec = ContractSpec(
        underlying="2330", product="CDF", multiplier=2000, margin_rate=0.135
    )
    assert spec.contract_value(1400) == 1400 * 2000
    assert spec.initial_margin(1400) == pytest.approx(1400 * 2000 * 0.135)
    assert spec.pnl(1400, 1401, 1) == pytest.approx(2000)
    assert spec.pnl(1400, 1399, 1) == pytest.approx(-2000)


def test_tick_rounding_and_marketable_price():
    spec = ContractSpec(underlying="2330", tick=0.5)
    assert spec.round_price(100.24) == 100.0
    assert spec.round_price(100.26) == 100.5
    # 買進取較高 tick、賣出取較低 tick
    assert spec.marketable_price(100.24, is_buy=True) == 100.5
    assert spec.marketable_price(100.24, is_buy=False) == 100.0


def test_rollover_window():
    spec = ContractSpec(underlying="2330", last_trading_date=date(2026, 1, 21))
    assert spec.in_roll_window(date(2026, 1, 19), days=2) is True
    assert spec.in_roll_window(date(2026, 1, 18), days=2) is False
    assert spec.days_to_expiry(date(2026, 1, 20)) == 1


def test_config_loads_and_validates():
    cfg = make_config()
    assert cfg.mode == "backtest"
    assert cfg.symbols[0].underlying == "2330"
    assert cfg.validate() == []


def test_config_rejects_bad_values():
    assert make_config(mode="unknown").validate() != []
    with pytest.raises(ConfigError):
        make_config(
            symbols=[{"underlying": "2330", "multiplier": 0, "margin_rate": 0.135}]
        )
    with pytest.raises(ConfigError):
        make_config(
            symbols=[{"underlying": "2330", "multiplier": 2000, "margin_rate": 1.5}]
        )


def test_paper_mode_requires_shioaji_source():
    cfg = make_config(mode="paper", data={"source": "synthetic"})
    errors = cfg.validate()
    assert any("shioaji" in err for err in errors)
