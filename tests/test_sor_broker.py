"""SorBroker 單元測試：mock PySorClient，不碰真單。"""
import json
from types import SimpleNamespace

import pytest

from tw_futures.broker.base import BrokerError, OrderRejected
from tw_futures.broker.sor import SOR_HOSTS, SorBroker
from tw_futures.contracts import ContractSpec
from tw_futures.models import Side


class FakeSorOrder:
    def __init__(self, **fields):
        self._fields = {k: str(v) for k, v in fields.items()}

    def get_field(self, name):
        return self._fields.get(name)


class FakeSorClient:
    def __init__(self, order_st="111", cum_qty="1", last_message=""):
        self.all_orders = {"FrfOrd": {}}
        self.sent = []
        self._order_st = order_st
        self._cum_qty = cum_qty
        self._last_message = last_message

    def send_order(self, account_id, req_name, req_fields):
        self.sent.append((account_id, req_name, req_fields))
        oid = f"ORD{len(self.all_orders['FrfOrd']) + 1}"
        self.all_orders["FrfOrd"][oid] = FakeSorOrder(
            OrderSt=self._order_st, CumQty=self._cum_qty,
            OrgPri=req_fields[9], Symbol=req_fields[6], LastMessage=self._last_message,
        )
        return True


def make_broker(client):
    broker = SorBroker.__new__(SorBroker)
    broker._client = client
    broker._account = SimpleNamespace(account_id="ACC", bkno="B002", ivac="2205", subac="")
    broker._positions = {}
    broker._poll_timeout = 1.0
    return broker


def spec():
    return ContractSpec(underlying="MTWN.2701", product="MTWN", multiplier=4.0)


def test_builds_req_fields_for_buy_open():
    client = FakeSorClient()
    broker = make_broker(client)
    broker.place_market_order(spec(), Side.BUY, 1, 3305.5, reduce_only=False)
    _, _, req = client.sent[0]
    assert req[5] == "B"          # side
    assert req[6] == "MTWN.2701"  # contract
    assert req[9] == "3305.5"     # price
    assert req[11] == "1"         # qty
    assert req[12] == "A"         # pos_eff = open
    assert req[16] == "SMX"       # exchange


def test_reduce_only_sets_close_pos_eff():
    client = FakeSorClient()
    broker = make_broker(client)
    broker.place_market_order(spec(), Side.SELL, 1, 3305.75, reduce_only=True)
    _, _, req = client.sent[0]
    assert req[5] == "S"
    assert req[12] == "C"         # pos_eff = close


def test_fill_on_filled_order():
    client = FakeSorClient(order_st="111", cum_qty="1")
    broker = make_broker(client)
    fill = broker.place_market_order(spec(), Side.BUY, 1, 3305.5)
    assert fill.symbol == "MTWN.2701"
    assert fill.qty == 1
    assert fill.price == 3305.5
    assert broker.positions["MTWN.2701"].qty == 1


def test_reject_on_8042():
    client = FakeSorClient(order_st="111", last_message="8042 signature error")
    broker = make_broker(client)
    with pytest.raises(OrderRejected):
        broker.place_market_order(spec(), Side.BUY, 1, 3305.5)


def test_broker_error_on_unfilled():
    client = FakeSorClient(order_st="101", cum_qty="0")
    broker = make_broker(client)
    with pytest.raises(BrokerError):
        broker.place_market_order(spec(), Side.BUY, 1, 3305.5)


def test_buy_then_sell_flattens_position():
    client = FakeSorClient()
    broker = make_broker(client)
    broker.place_market_order(spec(), Side.BUY, 1, 3305.5)
    assert broker.positions["MTWN.2701"].qty == 1
    broker.place_market_order(spec(), Side.SELL, 1, 3305.75, reduce_only=True)
    assert "MTWN.2701" not in broker.positions


def test_sor_hosts_are_order_hosts_not_mdc():
    # config.json 的 host（203.66.91.31:443）是 MDC 行情主機；下單主機必須是 port 6003
    assert SOR_HOSTS["test"] == "218.32.76.112:6003"
    assert SOR_HOSTS["prod"] == "210.59.255.56:6003"
    assert SOR_HOSTS["prod"] != "203.66.91.31:443"


def _cfg(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"host": "203.66.91.31:443", "user": "u", "pwd": "p"}),
                 encoding="utf-8")
    return str(p)


def test_unknown_env_raises(tmp_path):
    with pytest.raises(BrokerError, match="env 未知"):
        SorBroker(_cfg(tmp_path), env="bogus")


def test_prod_requires_live_flag(tmp_path, monkeypatch):
    monkeypatch.delenv("ENABLE_LIVE_TRADING", raising=False)
    with pytest.raises(BrokerError, match="ENABLE_LIVE_TRADING"):
        SorBroker(_cfg(tmp_path), env="prod")
