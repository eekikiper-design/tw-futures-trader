from datetime import datetime
from types import SimpleNamespace

import pytest

from tw_futures.broker.shioaji import ShioajiBroker, ShioajiSession
from tw_futures.constants import TAIPEI
from tw_futures.models import Position, Tick

from conftest import make_config


def test_bidask_stores_full_depth():
    session = ShioajiSession(make_config())
    session._code_to_symbol["QFFR1"] = "2330"
    session.latest["2330"] = Tick("2330", datetime(2026, 1, 5, 9, 0, tzinfo=TAIPEI), 100.0)
    bidask = SimpleNamespace(
        code="QFFR1",
        datetime=datetime(2026, 1, 5, 9, 0, tzinfo=TAIPEI),
        bid_price=[100.0, 99.5, 99.0, 98.5, 98.0],
        bid_volume=[10, 20, 30, 40, 50],
        ask_price=[100.5, 101.0, 101.5, 102.0, 102.5],
        ask_volume=[11, 21, 31, 41, 51],
    )

    session._handle_bidask(bidask)
    book = session.book_for("2330")

    assert book is not None
    assert len(book.bids) == 5
    assert len(book.asks) == 5
    assert book.best_bid == 100.0
    assert book.best_ask == 100.5
    assert book.spread == 0.5
    assert book.bid_depth == 150
    assert book.ask_depth == 155
    assert session.latest["2330"].bid == 100.0
    assert session.latest["2330"].ask == 100.5


def test_account_snapshot_maps_margin_fields():
    cfg = make_config()
    margin = SimpleNamespace(
        equity=1_234_567.0,
        available_margin=800_000.0,
        initial_margin=400_000.0,
        maintenance_margin=320_000.0,
        margin_call=0.0,
        risk_indicator=250.0,
    )
    api = SimpleNamespace(
        futopt_account=object(),
        margin=lambda account: margin,
    )
    session = SimpleNamespace(api=api)
    broker = ShioajiBroker(session=session, config=cfg)
    broker._positions = {
        "2330": Position(symbol="2330", qty=1, avg_price=100.0, multiplier=100)
    }

    snapshot = broker.account_snapshot(force=True)
    assert snapshot.equity == 1_234_567.0
    assert snapshot.available_margin == 800_000.0
    assert snapshot.initial_margin == 400_000.0
    assert snapshot.maintenance_margin == 320_000.0
    assert snapshot.risk_indicator == 250.0
    assert snapshot.margin_used == 400_000.0
    assert snapshot.source == "shioaji"
    assert snapshot.stale is False
    assert snapshot.positions[0].symbol == "2330"
    assert broker.equity == 1_234_567.0


def test_account_snapshot_falls_back_when_margin_fails():
    cfg = make_config()

    def fail(account):
        raise RuntimeError("margin unavailable")

    api = SimpleNamespace(futopt_account=object(), margin=fail)
    broker = ShioajiBroker(session=SimpleNamespace(api=api), config=cfg)
    snapshot = broker.account_snapshot(force=True)
    assert snapshot.source == "local_fallback"
    assert snapshot.stale is True
    assert snapshot.equity > 0
    assert snapshot.available_margin is not None


@pytest.mark.parametrize("available, expected_stale", [(0, False), (None, True), (float("nan"), True)])
def test_account_snapshot_does_not_reclassify_zero_or_missing_margin(available, expected_stale):
    margin = SimpleNamespace(equity=12345, available_margin=available, initial_margin=0)
    api = SimpleNamespace(futopt_account=object(), margin=lambda account: margin)
    broker = ShioajiBroker(session=SimpleNamespace(api=api), config=make_config())
    snapshot = broker.account_snapshot(force=True)
    assert snapshot.stale is expected_stale
    if not expected_stale:
        assert snapshot.available_margin == snapshot.initial_margin == snapshot.margin_used == 0
