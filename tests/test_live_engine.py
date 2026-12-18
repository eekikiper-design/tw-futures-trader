import json
import queue
from datetime import datetime

from tw_futures.broker.paper import PaperBroker
from tw_futures.constants import TAIPEI
from tw_futures.engine.live import LiveEngine
from tw_futures.models import Signal
from tw_futures.notify import Notifier
from tw_futures.risk.manager import RiskManager
from tw_futures.strategy.base import Strategy

from conftest import make_config


class FakeSession:
    """不需要 Shioaji 登入的假 session，只實作 LiveEngine 用到的介面。"""

    def __init__(self):
        self.tick_queue = queue.Queue()
        self.latest = {}
        self.resolved = []
        self.subscribed = []

    def resolve(self, spec):
        self.resolved.append(spec.underlying)
        return spec

    def subscribe(self, spec):
        self.subscribed.append(spec.underlying)


class OneShotBuyStrategy(Strategy):
    name = "one_shot"

    def __init__(self):
        super().__init__({})
        self.done = False

    def on_bar(self, bar, position=None):
        if self.done or (position is not None and position.qty != 0):
            return None
        self.done = True
        return Signal(
            symbol=bar.symbol,
            action="buy",
            reason="test",
            stop_distance=5.0,
            take_profit_distance=10.0,
        )


def build_engine(tmp_path):
    cfg = make_config()
    cfg.mode = "paper"
    # 測試使用固定歷史時間戳；把 streaming quality 門檻放寬，避免被誤判 stale
    cfg.data.stream_tick_stale_sec = 10**9
    cfg.data.stream_bar_stale_intervals = 10**9
    cfg.data.stream_halt_after_sec = 10**9
    broker = PaperBroker(cfg.risk.equity, cfg.costs)
    engine = LiveEngine(
        config=cfg,
        session=FakeSession(),
        strategy=OneShotBuyStrategy(),
        risk=RiskManager(cfg.risk),
        broker=broker,
        journal=None,
        notifier=Notifier(enabled=False),
        kill_switch_path=tmp_path / "KILL_SWITCH",
    )
    return cfg, broker, engine


def test_live_engine_enters_and_flattens_on_shutdown(tmp_path):
    cfg, broker, engine = build_engine(tmp_path)

    tz = TAIPEI
    for ts, price in [
        (datetime(2026, 1, 5, 8, 56, tzinfo=tz), 100.0),
        (datetime(2026, 1, 5, 8, 59, tzinfo=tz), 101.0),
        (datetime(2026, 1, 5, 9, 0, 1, tzinfo=tz), 102.0),  # 完成 09:00 這根 K
    ]:
        from tw_futures.models import Tick

        engine.session.tick_queue.put(Tick(symbol="2330", ts=ts, price=price))

    engine.run(duration_sec=1)

    assert engine.specs  # 契約已解析
    assert len(engine.trades) == 1  # 進場後 shutdown 平倉
    assert all(p.qty == 0 for p in broker.positions.values())
    assert engine.trades[0].net_pnl != 0


def test_live_engine_stops_immediately_when_kill_switch_exists(tmp_path):
    kill = tmp_path / "KILL_SWITCH"
    kill.write_text("stop", encoding="utf-8")
    cfg, broker, engine = build_engine(tmp_path)
    engine.kill_switch_path = kill

    engine.run(duration_sec=5)

    assert all(p.qty == 0 for p in broker.positions.values())
    assert engine.trades == []


def test_live_engine_writes_status_heartbeat(tmp_path):
    cfg, broker, engine = build_engine(tmp_path)
    engine.status_path = tmp_path / "status.json"

    tz = TAIPEI
    from tw_futures.models import Tick

    for ts, price in [
        (datetime(2026, 1, 5, 8, 56, tzinfo=tz), 100.0),
        (datetime(2026, 1, 5, 8, 59, tzinfo=tz), 101.0),
        (datetime(2026, 1, 5, 9, 0, 1, tzinfo=tz), 102.0),
    ]:
        engine.session.tick_queue.put(Tick(symbol="2330", ts=ts, price=price))

    engine.run(duration_sec=1)

    payload = json.loads((tmp_path / "status.json").read_text(encoding="utf-8"))
    assert payload["running"] is False
    assert payload["mode"] == "paper"
    assert payload["equity"] > 0
    assert "positions" in payload and "symbols" in payload
    assert payload["trades"] >= 1
    assert payload["last_event"]
    assert "quality" in payload
    assert "symbols" in payload["quality"]
    assert "features" in payload


def test_live_engine_records_error_into_status(tmp_path):
    cfg, broker, engine = build_engine(tmp_path)
    engine.status_path = tmp_path / "status.json"
    engine._record_error("模擬下單失敗：test")

    payload = json.loads((tmp_path / "status.json").read_text(encoding="utf-8"))
    assert payload["error_count"] == 1
    assert "模擬下單失敗" in payload["last_error"]
    assert payload["last_error_at"]
    assert "錯誤" in payload["last_event"]


class ExitStrategy(Strategy):
    name = "exit_only"

    def __init__(self):
        super().__init__({})

    def on_bar(self, bar, position=None):
        if position is not None and position.qty != 0:
            return Signal(symbol=bar.symbol, action="exit", reason="test exit")
        return None


class FakeCriticalQuality:
    critical = True

    def on_tick(self, tick, now=None):
        return None

    def on_bar(self, bar, now=None):
        return None

    def evaluate(self, now=None):
        return None

    def on_error(self, message, now=None):
        return None

    def snapshot(self, now=None):
        return {"status": "critical", "critical": True, "symbols": []}


def test_critical_quality_still_allows_strategy_exit(tmp_path):
    from tw_futures.models import Bar, Side

    cfg, broker, engine = build_engine(tmp_path)
    engine._prepare()
    spec = next(iter(engine.specs.values()))
    ts = datetime(2026, 1, 5, 9, 0, tzinfo=TAIPEI)
    broker.place_market_order(spec, Side.BUY, 1, 100.0, ts, reason="test entry")
    assert broker.positions["2330"].qty == 1

    engine.strategy = ExitStrategy()
    engine.stream_quality = FakeCriticalQuality()
    engine._handle_bar(Bar("2330", ts, 100.0, 101.0, 99.0, 100.0, 100.0))

    assert broker.positions["2330"].qty == 0
    assert len(engine.trades) == 1
    assert engine.trades[0].exit_reason == "strategy_exit"


def test_live_engine_blocks_entry_when_account_gate_halts(tmp_path):
    cfg, broker, engine = build_engine(tmp_path)
    from tw_futures.constants import TAIPEI
    from tw_futures.models import AccountSnapshot, Tick

    broker.account_snapshot = lambda force=False: AccountSnapshot(
        ts=datetime(2026, 1, 5, 9, 0, tzinfo=TAIPEI),
        equity=1_000_000,
        available_margin=0,
        margin_call=10_000,
        source="shioaji",
    )
    engine._update_account_risk(force=True)
    assert engine._account_halted is True

    for ts, price in [
        (datetime(2026, 1, 5, 8, 56, tzinfo=TAIPEI), 100.0),
        (datetime(2026, 1, 5, 8, 59, tzinfo=TAIPEI), 101.0),
        (datetime(2026, 1, 5, 9, 0, 1, tzinfo=TAIPEI), 102.0),
    ]:
        engine.session.tick_queue.put(Tick(symbol="2330", ts=ts, price=price))

    engine.run(duration_sec=1)
    assert engine.trades == []


def test_reconcile_failure_blocks_new_orders_until_success(tmp_path, monkeypatch):
    from tw_futures.models import Bar

    cfg, broker, engine = build_engine(tmp_path)
    cfg.risk.account_reconcile_sec = 1
    engine._prepare()
    clock = [10.0]
    monkeypatch.setattr("tw_futures.engine.live.time.monotonic", lambda: clock[0])
    result = {"ok": False}
    engine.session.reconcile_orders = lambda: result
    sent = []
    monkeypatch.setattr(engine.kernel, "execute_signal", lambda *a, **kw: sent.append(kw))
    monkeypatch.setattr(engine, "_ref_price", lambda *_: 100)
    bar = Bar("2330", datetime(2026, 1, 5, 9, tzinfo=TAIPEI), 100, 101, 99, 100, 1)
    signal = Signal(symbol="2330", action="buy", reason="test")
    engine._handle_signal(signal, bar)
    assert engine._reconcile_reason and not sent
    result["ok"] = True
    engine._handle_signal(signal, bar)
    assert engine._reconcile_reason and not sent  # no actual retry yet
    clock[0] += 2
    engine._handle_signal(signal, bar)
    assert not engine._reconcile_reason and len(sent) == 1
