"""紅隊第 4 項（E2）最小離線重播：逾時取消未確認、晚成交、重複／亂序回報、重啟缺口。

範圍與非聲明
------------
- 全部使用記憶體 fake SDK/session 形狀與 ``tmp_path``；不匯入 ``shioaji``、不 login/connect、
  不送真單、不讀 .env／憑證／原始日誌、不觸碰常駐狀態或排程。
- fake 只證明「本專案程式收到這種回報形狀時怎麼做」，**不是**正式 SDK 欄位、終態、
  cancel 後是否仍成交、callback 是否補送／重送等契約的認證。券商契約仍待人工比對文件
  或去識別化封包；本檔不提供那個證據。
- ``test_protection_*``：目前工作樹已可證的 fail-closed 防護，應維持通過。
- ``test_characterization_*``：刻畫目前**仍不安全或仍不完整**的行為。這些測試現在必須
  通過，才表示缺口可重現；若日後修正，它們應失敗並改寫成 protection／acceptance 測試
  （或由持久化重啟對帳的真路徑測試取代）。不可把 characterization 當成保證。
- 不在本檔範圍：雙腿補償（見 test_spread_broker.py）、行情／部位／保證金對帳、kill switch
  流程與任何實盤接線。本檔不新增平倉、重試或實盤路徑。

execution/restart.py 的純函式現行規格是「非終態一律 HALT」；本檔刻意不 import 它，也不把
舊的 Pending/Submitted 行為釘成規格。這裡證明的是 broker 實際輸出什麼、以及目前沒有任何
持久化輸入可以餵給那個 helper。
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from types import SimpleNamespace

import pytest

from tw_futures.broker.base import BrokerError, OrderRejected
from tw_futures.broker.shioaji import ShioajiBroker, ShioajiSession
from tw_futures.constants import TAIPEI
from tw_futures.contracts import ContractSpec
from tw_futures.models import Fill, Side
from tw_futures.storage import TradeJournal

from conftest import make_config


SPEC = ContractSpec(underlying="2330", product="QFF", multiplier=100, margin_rate=0.135)


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += max(float(seconds), 0.001)


@pytest.fixture
def offline_clock(monkeypatch):
    clock = _Clock()
    monkeypatch.setattr("tw_futures.broker.shioaji.time.monotonic", clock.monotonic)
    monkeypatch.setattr("tw_futures.broker.shioaji.time.sleep", clock.sleep)
    return clock


@pytest.fixture(autouse=True)
def _isolated_tmp_cwd(tmp_path, monkeypatch, offline_clock):
    # place_market_order 會檢查相對路徑的 KillSwitch()；固定到空的 tmp，不讓測試看到 repo 的檔案。
    monkeypatch.chdir(tmp_path)


def _deal(quantity: int, price: float = 1500.0, deal_id: str = "D1"):
    return SimpleNamespace(id=deal_id, quantity=quantity, price=price)


def _trade(order_id: str, status: str, *, deal_quantity=None, deals=()):
    return SimpleNamespace(
        order=SimpleNamespace(id=order_id),
        status=SimpleNamespace(
            status=status,
            deal_quantity=deal_quantity,
            deals=list(deals),
        ),
    )


def _confirm(status: str, *, deal_quantity, deals=()):
    """回傳 fake 券商 hook：把 trade 的可見回報改成指定的終態快照。"""

    def apply(api, trade):
        trade.status.status = status
        trade.status.deal_quantity = deal_quantity
        trade.status.deals = list(deals)

    return apply


class ScriptedApi:
    """ShioajiBroker.place_market_order 用到的最小 fake SDK 表面。"""

    def __init__(self, trades, *, on_update=None, cancel=None, place_error=None):
        self.trades = list(trades)
        self.on_update = on_update
        self.cancel = cancel
        self.place_error = place_error
        self.futopt_account = object()
        self.sent_orders = []
        self.cancel_calls = []
        self.update_calls = 0

    def place_order(self, contract, order):
        self.sent_orders.append(order)
        if self.place_error is not None:
            raise self.place_error
        return self.trades[min(len(self.sent_orders) - 1, len(self.trades) - 1)]

    def update_status(self, *args, **kwargs):
        if args:  # 帳號層級 update_status(account)，本檔未走這條
            return None
        self.update_calls += 1
        if self.on_update is not None:
            self.on_update(self, kwargs["trade"])

    def cancel_order(self, trade):
        self.cancel_calls.append(trade)
        if isinstance(self.cancel, BaseException):
            raise self.cancel
        if self.cancel is not None:
            self.cancel(self, trade)


def _fake_sj():
    return SimpleNamespace(
        FuturesOrder=lambda **kwargs: SimpleNamespace(**kwargs),
        Action=SimpleNamespace(Buy="buy", Sell="sell"),
        FuturesPriceType=SimpleNamespace(LMT="limit"),
        TimeInForce=SimpleNamespace(IOC="ioc"),
        FuturesOCType=SimpleNamespace(Auto="auto"),
    )


def _session(api):
    # 真正建 ShioajiSession 只配置佇列與欄位；不呼叫 connect()，不載入 SDK、不登入。
    session = ShioajiSession(make_config())
    session.api = api
    session.sj = _fake_sj()
    session.book_for = lambda symbol: None
    session.contract_for = lambda spec: SimpleNamespace(code="QFFR1")
    session.snapshot = lambda spec: {"ask": 1500.0, "bid": 1499.0, "close": 1500.0}
    return session


def _broker(api, *, timeout: float = 0.05):
    cfg = make_config()
    cfg.execution.order_timeout_sec = timeout
    return ShioajiBroker(_session(api), cfg)


def _expect_gate_blocks_next_send(broker, api):
    sent_before = len(api.sent_orders)
    cancels_before = len(api.cancel_calls)
    updates_before = api.update_calls
    with pytest.raises(BrokerError, match="已暫停送單"):
        broker.place_market_order(SPEC, Side.BUY, 1, 1500.0)
    assert len(api.sent_orders) == sent_before
    assert len(api.cancel_calls) == cancels_before
    assert api.update_calls == updates_before


# ---------------------------------------------------------------------------
# 已可證的防護（目前工作樹的 fail-closed 行為）
# ---------------------------------------------------------------------------


def test_protection_place_exception_keeps_gate_closed_without_retry():
    api = ScriptedApi([], place_error=ConnectionError("fake: response lost after send"))
    broker = _broker(api)

    with pytest.raises(BrokerError, match="送單結果不明"):
        broker.place_market_order(SPEC, Side.BUY, 2, 1500.0)

    assert len(api.sent_orders) == 1
    assert api.cancel_calls == []
    assert api.update_calls == 0
    assert broker.positions == {}
    assert broker._unresolved_order and "未確認" in broker._unresolved_order
    _expect_gate_blocks_next_send(broker, api)


def test_protection_cancel_exception_without_terminal_report_stays_blocked():
    trade = _trade("fake-1", "PendingSubmit", deal_quantity=0)
    api = ScriptedApi([trade], cancel=RuntimeError("fake: cancel channel down"))
    broker = _broker(api)

    with pytest.raises(BrokerError, match="未取得委託終態") as excinfo:
        broker.place_market_order(SPEC, Side.BUY, 2, 1500.0)

    assert "fake-1" in str(excinfo.value) and "PendingSubmit" in str(excinfo.value)
    assert len(api.sent_orders) == 1
    assert api.cancel_calls == [trade]
    assert api.update_calls > 0
    assert broker.positions == {}
    assert broker._unresolved_order and "fake-1" in broker._unresolved_order
    _expect_gate_blocks_next_send(broker, api)


def test_protection_partial_then_confirmed_cancel_books_only_confirmed_quantity():
    confirmed = [_deal(1, 1500.0, "D1")]
    trade = _trade("fake-2", "PartFilled", deal_quantity=1, deals=confirmed)
    api = ScriptedApi(
        [trade], cancel=_confirm("Cancelled", deal_quantity=1, deals=confirmed)
    )
    broker = _broker(api)

    fill = broker.place_market_order(SPEC, Side.BUY, 3, 1490.0)

    assert fill.qty == 1  # 不是原始委託量 3
    assert fill.price == pytest.approx(1500.0)
    assert fill.order_id == "fake-2"
    assert broker.positions["2330"].qty == 1
    assert broker._unresolved_order is None
    assert len(api.sent_orders) == 1
    assert api.cancel_calls == [trade]


def test_protection_timeout_with_visible_partial_does_not_book_or_clear_gate():
    trade = _trade("fake-3", "PartFilled", deal_quantity=1, deals=[_deal(1, 1500.0, "D1")])
    # fake 接受 cancel 呼叫，但回報永遠停在 PartFilled（沒有終態確認）。
    api = ScriptedApi([trade])
    broker = _broker(api)

    with pytest.raises(BrokerError, match="未取得委託終態") as excinfo:
        broker.place_market_order(SPEC, Side.BUY, 2, 1500.0)

    assert "PartFilled" in str(excinfo.value)
    assert api.cancel_calls == [trade]
    assert broker.positions == {}  # 已知部分成交也不逕行入帳；留待人工對帳
    assert broker.realized_pnl == 0.0
    assert broker._unresolved_order
    _expect_gate_blocks_next_send(broker, api)


@pytest.mark.parametrize(
    ("status", "deal_quantity", "deals", "requested", "match"),
    [
        ("Filled", 0, [], 3, "終態缺少可核對成交量"),
        ("Filled", 2, [_deal(2, 1500.0, "D1")], 3, "終態與成交口數不符"),
        ("Filled", 4, [_deal(4, 1500.0, "D1")], 3, "終態與成交口數不符"),
    ],
    ids=["filled-without-deals", "filled-under-requested", "filled-over-requested"],
)
def test_protection_unverifiable_filled_terminal_is_not_applied(
    status, deal_quantity, deals, requested, match
):
    trade = _trade("fake-4", status, deal_quantity=deal_quantity, deals=deals)
    api = ScriptedApi([trade])
    broker = _broker(api)

    with pytest.raises(BrokerError, match=match):
        broker.place_market_order(SPEC, Side.BUY, requested, 1500.0)

    assert len(api.sent_orders) == 1
    assert api.cancel_calls == []
    assert broker.positions == {}
    assert broker._unresolved_order
    _expect_gate_blocks_next_send(broker, api)


def test_protection_cancel_report_with_contradictory_deal_quantity_stays_blocked():
    deals = [_deal(1, 1500.0, "D1")]
    trade = _trade("fake-5", "PartFilled", deal_quantity=0, deals=deals)
    api = ScriptedApi([trade], cancel=_confirm("Cancelled", deal_quantity=0, deals=deals))
    broker = _broker(api)

    with pytest.raises(BrokerError, match="終態與成交口數不符"):
        broker.place_market_order(SPEC, Side.BUY, 2, 1500.0)

    assert api.cancel_calls == [trade]
    assert broker.positions == {}
    assert broker._unresolved_order
    _expect_gate_blocks_next_send(broker, api)


def test_protection_definite_reject_releases_gate():
    trade = _trade("fake-6", "Failed", deal_quantity=0)
    api = ScriptedApi([trade])
    broker = _broker(api)

    with pytest.raises(OrderRejected, match="委託 Failed"):
        broker.place_market_order(SPEC, Side.BUY, 1, 1500.0)

    assert broker._unresolved_order is None
    assert broker.positions == {}
    assert len(api.sent_orders) == 1
    assert api.cancel_calls == []


def test_protection_reject_with_fill_data_stays_blocked():
    trade = _trade("fake-7", "Failed", deal_quantity=1, deals=[_deal(1, 1500.0, "D1")])
    api = ScriptedApi([trade])
    broker = _broker(api)

    with pytest.raises(BrokerError, match="拒單回報與成交資料矛盾"):
        broker.place_market_order(SPEC, Side.BUY, 1, 1500.0)

    assert broker.positions == {}
    assert broker._unresolved_order
    _expect_gate_blocks_next_send(broker, api)


# ---------------------------------------------------------------------------
# Characterization：目前仍存在的缺口（現在通過＝缺口可重現，不是安全保證）
# ---------------------------------------------------------------------------


def test_characterization_deal_callback_before_terminal_report_is_only_logged():
    """GAP：_on_order_event 只把事件 append 到 process-local deque；送單結果的成交模型只看
    trade.status。即使 FuturesDeal 在取消確認前已送達，Cancelled＋空 deals 仍被當零成交，
    gate 也會清除。此為 fake 的亂序／矛盾回報形狀，非正式 SDK 行為證明。
    """
    trade = _trade("fake-8", "PendingSubmit", deal_quantity=0)
    api = ScriptedApi([trade])
    broker = _broker(api)
    session = broker.session

    def cancel_after_visible_deal(api, trade):
        session._on_order_event(
            "FuturesDeal",
            {
                "event_id": "evt-deal-before-terminal",
                "trade_id": "T-fake-8",
                "operation": "Deal",
                "order": {"id": "fake-8"},
                "code": "QFFR1",
                "price": 1500.0,
                "quantity": 1,
            },
        )
        _confirm("Cancelled", deal_quantity=0, deals=[])(api, trade)

    api.cancel = cancel_after_visible_deal

    with pytest.raises(OrderRejected):
        broker.place_market_order(SPEC, Side.BUY, 1, 1500.0)

    assert [e["event_id"] for e in session.order_events] == ["evt-deal-before-terminal"]
    assert session.order_events[0]["state"] == "FuturesDeal"
    assert session.order_events[0]["quantity"] == 1
    assert broker.positions == {}
    assert broker._unresolved_order is None


def test_characterization_late_deal_after_confirmed_no_fill_does_not_book_or_reopen_gate():
    """GAP：晚成交 callback 只留事件，不更新部位、不重新凍結新送單；下一筆照常送出。"""
    first = _trade("fake-9", "PendingSubmit", deal_quantity=0)
    second = _trade("fake-10", "PendingSubmit", deal_quantity=0)
    api = ScriptedApi(
        [first, second], cancel=_confirm("Cancelled", deal_quantity=0, deals=[])
    )
    broker = _broker(api)

    with pytest.raises(OrderRejected):
        broker.place_market_order(SPEC, Side.BUY, 1, 1500.0)
    assert broker.positions == {}
    assert broker._unresolved_order is None
    assert len(api.sent_orders) == 1

    broker.session._on_order_event(
        "FuturesDeal",
        {
            "event_id": "evt-late",
            "trade_id": "T-late",
            "operation": "Deal",
            "order": {"id": "fake-9"},
            "code": "QFFR1",
            "price": 1500.0,
            "quantity": 1,
        },
    )
    assert broker.session.order_events[-1]["order_id"] == "fake-9"
    assert broker.session.order_events[-1]["state"] == "FuturesDeal"
    assert broker.positions == {}
    assert broker.realized_pnl == 0.0
    assert broker._unresolved_order is None

    # gate 已開：下一筆真的送出了（此 fake 也回 Cancelled/0，所以最後仍丟 OrderRejected）。
    with pytest.raises(OrderRejected):
        broker.place_market_order(SPEC, Side.BUY, 1, 1500.0)
    assert len(api.sent_orders) == 2
    assert broker.positions == {}


def test_characterization_duplicate_deal_rows_with_same_id_are_double_counted():
    """GAP：_trade_to_fill 直接加總 trade.status.deals 的列，未以成交 ID 去重。同一 deal id
    重複兩列會被當成兩口成交（fake 的總量欄也一致為 2）。真實 SDK 是否會重送／修訂同一成交
    列未驗；若會，需以成交 ID 去重並與券商成交量對帳。
    """
    duplicate_rows = [_deal(1, 1500.0, "D1"), _deal(1, 1500.0, "D1")]
    trade = _trade("fake-11", "Filled", deal_quantity=2, deals=duplicate_rows)
    api = ScriptedApi([trade])
    broker = _broker(api)

    fill = broker.place_market_order(SPEC, Side.BUY, 2, 1500.0)

    assert fill.qty == 2
    assert broker.positions["2330"].qty == 2
    assert broker._unresolved_order is None


def test_characterization_callback_events_keep_arrival_order_duplicates_and_are_not_persisted(
    tmp_path,
):
    """GAP：callback 事件按到達順序 append、同 event_id 重送仍重複保留、無去重或持久化；
    佇列是有界 process memory（maxlen=1000）。"""
    session = ShioajiSession(make_config())
    base = {"code": "QFFR1", "price": 1500.0, "quantity": 1, "order": {"id": "fake-12"}}

    session._on_order_event("FuturesDeal", {"event_id": "evt-2", "trade_id": "T1", **base})
    session._on_order_event("FuturesOrder", {"event_id": "evt-1", "trade_id": "T1", **base})
    session._on_order_event("FuturesDeal", {"event_id": "evt-2", "trade_id": "T1", **base})

    assert [e["event_id"] for e in session.order_events] == ["evt-2", "evt-1", "evt-2"]
    assert [e["state"] for e in session.order_events] == [
        "FuturesDeal",
        "FuturesOrder",
        "FuturesDeal",
    ]
    assert session._last_order_event["event_id"] == "evt-2"
    assert session.order_events.maxlen == 1000
    assert list(tmp_path.iterdir()) == []


def test_characterization_restart_drops_unresolved_gate_event_log_and_late_old_fill(tmp_path):
    """GAP（重啟級）：_unresolved_order 與 order_events 都只在記憶體。以新 session/broker
    物件模擬重啟，不讀任何磁碟狀態：先前未確認委託的停送閘消失、事件紀錄清空、新委託可再送；
    之後舊委託的晚成交 callback 只 append，入帳的是新委託的 1 口，不是券商實際的 2 口。
    本測試沒有啟停任何真實服務，只建立新的 Python 物件。
    """
    old_trade = _trade("fake-old", "PendingSubmit", deal_quantity=0)
    old_api = ScriptedApi([old_trade])
    old_broker = _broker(old_api)
    old_broker.session._on_order_event(
        "FuturesOrder",
        {"event_id": "evt-old-order", "order": {"id": "fake-old"}, "code": "QFFR1"},
    )

    with pytest.raises(BrokerError, match="未取得委託終態"):
        old_broker.place_market_order(SPEC, Side.BUY, 1, 1500.0)
    assert old_broker._unresolved_order
    assert len(old_api.sent_orders) == 1
    assert len(old_broker.session.order_events) == 1
    assert list(tmp_path.iterdir()) == []  # 磁碟上沒有委託意圖、ID 或停送閘

    # 模擬重啟：全新的 session/broker，沒有從磁碟載入任何東西。
    new_trade = _trade("fake-new", "Filled", deal_quantity=1, deals=[_deal(1, 1500.0, "D-new")])
    new_api = ScriptedApi([new_trade])
    new_broker = _broker(new_api)
    assert new_broker._unresolved_order is None
    assert len(new_broker.session.order_events) == 0

    fill = new_broker.place_market_order(SPEC, Side.BUY, 1, 1500.0)
    assert fill.qty == 1
    assert len(new_api.sent_orders) == 1
    assert new_broker.positions["2330"].qty == 1

    # 重啟前那筆未確認委託的晚成交，到新 session 只留事件。
    new_broker.session._on_order_event(
        "FuturesDeal",
        {
            "event_id": "evt-old-late",
            "trade_id": "T-old",
            "order": {"id": "fake-old"},
            "code": "QFFR1",
            "price": 1500.0,
            "quantity": 1,
        },
    )
    assert new_broker.session.order_events[-1]["order_id"] == "fake-old"
    assert new_broker.positions["2330"].qty == 1  # 不是 2；舊成交完全未對帳
    assert new_broker._unresolved_order is None
    assert list(tmp_path.iterdir()) == []


def test_characterization_journal_fills_schema_drops_broker_order_id(tmp_path):
    """GAP：即使呼叫端把 Fill 寫入 journal，fills schema 沒有 order_id 欄，log_fill 也不保存
    Fill.order_id；另 log_order 在 LIVE 下單路徑沒有呼叫端。故現有 journal 無法以券商
    委託／成交 ID 重啟對帳（本測試只刻畫儲存邊界，不把 journal 當成即時委託狀態）。
    """
    db = tmp_path / "journal.sqlite"
    fill = Fill(
        symbol="2330",
        side=Side.BUY,
        qty=1,
        price=1500.0,
        ts=datetime(2026, 1, 5, 9, 30, tzinfo=TAIPEI),
        fee=40.0,
        tax=3.0,
        order_id="fake-order-id",
    )
    with TradeJournal(db) as journal:
        journal.start_run("paper", {})
        journal.log_fill(fill)

    with sqlite3.connect(db) as conn:
        columns = [row[1] for row in conn.execute("PRAGMA table_info(fills)")]
        rows = conn.execute("SELECT symbol, qty, price, reason FROM fills").fetchall()

    assert "order_id" not in columns
    assert rows == [("2330", 1, 1500.0, "")]
