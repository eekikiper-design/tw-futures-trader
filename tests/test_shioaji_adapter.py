from datetime import date, datetime
from types import SimpleNamespace

import pandas as pd
import pytest

from tw_futures.broker.shioaji import ShioajiBroker, ShioajiSession
from tw_futures.constants import TAIPEI
from tw_futures.contracts import ContractSpec
from tw_futures.data.shioaji_feed import date_chunks, kbars_to_frame
from tw_futures.broker.base import BrokerError, OrderRejected
from tw_futures.models import Side

from conftest import make_config


def test_date_chunks_respect_30_day_limit():
    chunks = list(date_chunks(date(2026, 1, 1), date(2026, 3, 1), 29))
    assert len(chunks) == 3
    for start, end in chunks:
        assert (end - start).days + 1 <= 29
    assert chunks[0][0] == date(2026, 1, 1)
    assert chunks[-1][1] == date(2026, 3, 1)


def test_kbars_to_frame_converts_ns_to_taipei_wall_clock():
    ts = int(pd.Timestamp("2026-01-05 09:01:00").value)
    fake = SimpleNamespace(
        ts=[ts],
        Open=[100.0],
        High=[101.0],
        Low=[99.0],
        Close=[100.5],
        Volume=[5],
    )
    frame = kbars_to_frame(fake)
    assert len(frame) == 1
    assert str(frame.index.tz) == "Asia/Taipei"
    assert frame.index[0].hour == 9 and frame.index[0].minute == 1
    assert frame.iloc[0]["close"] == 100.5


def test_choose_front_prefers_matching_contract_size():
    infos = [
        SimpleNamespace(code="CDFR1", contract_size=2000, delivery_month="202601"),
        SimpleNamespace(code="QFFR1", contract_size=100, delivery_month="202601"),
        SimpleNamespace(code="CDFH6", contract_size=2000, delivery_month="202603"),
    ]
    chosen = ShioajiSession._choose_front(infos, preferred_size=100)
    assert chosen.code == "QFFR1"
    chosen = ShioajiSession._choose_front(infos, preferred_size=2000)
    assert chosen.code == "CDFR1"


def test_trade_to_fill_uses_weighted_deal_price():
    cfg = make_config()
    broker = ShioajiBroker(session=SimpleNamespace(), config=cfg)
    spec = ContractSpec(underlying="2330", product="QFF", multiplier=100, margin_rate=0.135)
    ts = datetime(2026, 1, 5, 9, 30, tzinfo=TAIPEI)

    trade = SimpleNamespace(
        status=SimpleNamespace(
            status="Filled",
            deals=[
                SimpleNamespace(price=1500.0, quantity=1),
                SimpleNamespace(price=1502.0, quantity=1),
            ],
        ),
        order=SimpleNamespace(id="order-1"),
    )
    fill = broker._trade_to_fill(spec, Side.BUY, 2, trade, 1500.0, ts, "test")
    assert fill.qty == 2
    assert fill.price == pytest.approx(1501.0)
    assert fill.fee == pytest.approx(80.0)
    assert fill.tax == pytest.approx(0.00002 * 1501 * 2 * 100)
    assert fill.order_id == "order-1"


def test_trade_to_fill_does_not_guess_requested_quantity():
    cfg = make_config()
    broker = ShioajiBroker(session=SimpleNamespace(), config=cfg)
    spec = ContractSpec(underlying="2330", product="QFF", multiplier=100, margin_rate=0.135)
    trade = SimpleNamespace(
        status=SimpleNamespace(status="Filled", deals=[], deal_quantity=0),
        order=SimpleNamespace(id="order-2"),
    )
    with pytest.raises(OrderRejected):
        broker._trade_to_fill(spec, Side.BUY, 3, trade, 1500.0, None, "test")


def test_trade_to_fill_accepts_partial_deal_quantity():
    cfg = make_config()
    broker = ShioajiBroker(session=SimpleNamespace(), config=cfg)
    spec = ContractSpec(underlying="2330", product="QFF", multiplier=100, margin_rate=0.135)
    trade = SimpleNamespace(
        status=SimpleNamespace(status="PartFilled", deals=[], deal_quantity=2),
        order=SimpleNamespace(id="order-3"),
    )
    fill = broker._trade_to_fill(spec, Side.BUY, 3, trade, 1500.0, None, "test")
    assert fill.qty == 2
    assert fill.price == 1500.0


@pytest.mark.parametrize("terminal_after_cancel, expect_qty", [(False, None), (True, 1)])
def test_cancel_request_alone_cannot_clear_unknown_order(monkeypatch, tmp_path, terminal_after_cancel, expect_qty):
    monkeypatch.chdir(tmp_path)
    cfg = make_config()
    cfg.execution.order_timeout_sec = .2
    elapsed = [0.0]
    monkeypatch.setattr("tw_futures.broker.shioaji.time.monotonic", lambda: elapsed[0])

    def sleep(seconds):
        elapsed[0] += max(seconds, .001)

    monkeypatch.setattr("tw_futures.broker.shioaji.time.sleep", sleep)
    trade = SimpleNamespace(order=SimpleNamespace(id="fake-1"), status=SimpleNamespace(
        status="PartFilled", deal_quantity=1, deals=[SimpleNamespace(quantity=1, price=1500)],
    ))
    sent, cancels = [], []

    def update(trade):
        if cancels and terminal_after_cancel:
            trade.status.status = "Cancelled"

    api = SimpleNamespace(futopt_account=object(), update_status=update,
                          cancel_order=lambda trade: cancels.append(trade),
                          place_order=lambda contract, order: (sent.append(order), trade)[1])
    sj = SimpleNamespace(FuturesOrder=SimpleNamespace, Action=SimpleNamespace(Buy="B", Sell="S"),
                         FuturesPriceType=SimpleNamespace(LMT="LMT"), TimeInForce=SimpleNamespace(IOC="IOC"),
                         FuturesOCType=SimpleNamespace(Auto="Auto"))
    session = SimpleNamespace(api=api, sj=sj, book_for=lambda symbol: None, contract_for=lambda spec: object(),
                              snapshot=lambda spec: {"ask": 1500})
    broker = ShioajiBroker(session, cfg)
    spec = ContractSpec(underlying="2330", product="QFF", multiplier=100, margin_rate=0.135)
    if expect_qty is None:
        with pytest.raises(BrokerError, match="未取得委託終態"):
            broker.place_market_order(spec, Side.BUY, 2, 1500)
        with pytest.raises(BrokerError, match="已暫停送單"):
            broker.place_market_order(spec, Side.BUY, 2, 1500)
        assert not broker.positions
    else:
        assert broker.place_market_order(spec, Side.BUY, 2, 1500).qty == expect_qty
        assert broker.positions["2330"].qty == expect_qty
    assert len(sent) == len(cancels) == 1


def test_order_event_callback_records_event_id():
    session = ShioajiSession(make_config())
    session._on_order_event(
        "FuturesDeal",
        {
            "event_id": "v1:test:1",
            "trade_id": "trade-1",
            "code": "QFFR1",
            "price": 1500.0,
            "quantity": 1,
        },
    )
    assert session.order_events[-1]["event_id"] == "v1:test:1"
    assert session.order_events[-1]["state"] == "FuturesDeal"
    assert session._last_order_event["trade_id"] == "trade-1"


def test_connect_forces_token_refresh(monkeypatch):
    """1.7.6+ 若 API Key 含 signed=False 帳戶，沿用 token pool 會 406；必須 force_refresh。"""
    created = {}

    class FakeApi:
        def __init__(self, simulation=True):
            self.simulation = simulation
            self.login_kwargs = None
            self.futopt_account = SimpleNamespace(account_id="F", person_id="p")
            created["api"] = self

        def login(self, **kwargs):
            self.login_kwargs = kwargs
            return [SimpleNamespace(account_type="Futures", signed=False)]

        def set_on_tick_fop_v1_callback(self, callback):
            self.tick_callback = callback

        def set_on_bidask_fop_v1_callback(self, callback):
            self.bidask_callback = callback

        def set_order_callback(self, callback):
            self.order_callback = callback

        def subscribe_trade(self, account):
            self.trade_account = account

    monkeypatch.setenv("SJ_API_KEY", "test-key")
    monkeypatch.setenv("SJ_SEC_KEY", "test-secret")
    monkeypatch.setattr("shioaji.Shioaji", FakeApi)

    session = ShioajiSession(make_config()).connect()

    assert created["api"].login_kwargs["force_refresh"] is True
    assert len(session.accounts) == 1


def test_kill_switch_blocks_open_but_allows_close(monkeypatch, tmp_path):
    """KILL_SWITCH active：開倉（reduce_only=False）拒單，平倉（reduce_only=True）放行。"""
    monkeypatch.chdir(tmp_path)
    from tw_futures.execution.kill_switch import KillSwitch
    KillSwitch().activate("test")

    cfg = make_config()
    trade = SimpleNamespace(order=SimpleNamespace(id="ks-1"), status=SimpleNamespace(
        status="Filled", deal_quantity=1, deals=[SimpleNamespace(quantity=1, price=1500)],
    ))
    sent = []

    def update(trade):
        pass

    api = SimpleNamespace(futopt_account=object(), update_status=update,
                          place_order=lambda contract, order: (sent.append(order), trade)[1])
    sj = SimpleNamespace(FuturesOrder=SimpleNamespace, Action=SimpleNamespace(Buy="B", Sell="S"),
                         FuturesPriceType=SimpleNamespace(LMT="LMT"), TimeInForce=SimpleNamespace(IOC="IOC"),
                         FuturesOCType=SimpleNamespace(Auto="Auto"))
    session = SimpleNamespace(api=api, sj=sj, book_for=lambda symbol: None,
                              contract_for=lambda spec: object(),
                              snapshot=lambda spec: {"ask": 1500})
    broker = ShioajiBroker(session, cfg)
    spec = ContractSpec(underlying="2330", product="QFF", multiplier=100, margin_rate=0.135)

    # 開倉：KILL_SWITCH 拒單，未送出
    with pytest.raises(OrderRejected, match="拒絕開新倉"):
        broker.place_market_order(spec, Side.BUY, 1, 1500)
    assert not sent

    # 平倉：放行，成功送單成交
    fill = broker.place_market_order(spec, Side.BUY, 1, 1500, reduce_only=True)
    assert fill.qty == 1
    assert len(sent) == 1
