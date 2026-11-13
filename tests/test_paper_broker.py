from datetime import datetime

import pytest

from tw_futures.broker.paper import PaperBroker
from tw_futures.constants import TAIPEI
from tw_futures.contracts import ContractSpec
from tw_futures.models import Side

from conftest import make_config


def setup():
    cfg = make_config()
    spec = ContractSpec.from_symbol_config(cfg.primary_symbol)
    broker = PaperBroker(cfg.risk.equity, cfg.costs)
    ts = datetime(2026, 1, 5, 9, 0, tzinfo=TAIPEI)
    return cfg, spec, broker, ts


def test_long_round_trip_pnl_fees_and_tax():
    cfg, spec, broker, ts = setup()
    assert spec.multiplier == 100
    # tick at 1500 元 = 1 元；買進滑價 1 tick
    entry = broker.place_market_order(spec, Side.BUY, 1, 1500.0, ts)
    assert entry.price == 1501.0
    assert broker.positions["2330"].qty == 1

    entry_tax = 0.00002 * 1501 * 100
    assert broker.equity == pytest.approx(1_000_000 - 40 - entry_tax)
    assert broker.margin_used == pytest.approx(1501 * 100 * 0.135)

    broker.mark({"2330": 1510.0})
    assert broker.unrealized_pnl() == pytest.approx((1510 - 1501) * 100)

    exit_fill = broker.place_market_order(spec, Side.SELL, 1, 1510.0, ts)
    assert exit_fill.price == 1509.0  # 賣出滑價向下
    assert broker.positions["2330"].qty == 0

    gross = (1509 - 1501) * 100
    total_fees = 80.0
    total_tax = 0.00002 * 1501 * 100 + 0.00002 * 1509 * 100
    assert broker.realized_pnl == pytest.approx(gross)
    assert broker.equity == pytest.approx(1_000_000 + gross - total_fees - total_tax)
    assert broker.margin_used == 0.0


def test_short_round_trip():
    cfg, spec, broker, ts = setup()
    broker.place_market_order(spec, Side.SELL, 2, 1500.0, ts)
    pos = broker.positions["2330"]
    assert pos.qty == -2
    broker.mark({"2330": 1490.0})
    assert broker.unrealized_pnl() == pytest.approx((1499 - 1490) * 2 * 100)

    broker.place_market_order(spec, Side.BUY, 2, 1490.0, ts)
    assert broker.positions["2330"].qty == 0
    # 進場 1499（賣出滑價），出場 1491（買進滑價）
    assert broker.realized_pnl == pytest.approx((1499 - 1491) * 2 * 100)


def test_add_position_averages_price():
    cfg, spec, broker, ts = setup()
    broker.place_market_order(spec, Side.BUY, 1, 1500.0, ts)
    broker.place_market_order(spec, Side.BUY, 1, 1520.0, ts)
    pos = broker.positions["2330"]
    assert pos.qty == 2
    assert pos.avg_price == pytest.approx((1501 + 1521) / 2)
    assert pos.entry_fees == pytest.approx(80.0)
