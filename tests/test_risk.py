from datetime import date, datetime

import pytest

from tw_futures.constants import TAIPEI
from tw_futures.contracts import ContractSpec
from tw_futures.models import AccountSnapshot, Bar, Position
from tw_futures.config import RiskConfig
from tw_futures.risk.manager import RiskManager

from conftest import make_config


def make_risk():
    cfg = make_config()
    return cfg, RiskManager(cfg.risk)


def test_position_sizing_respects_risk_budget():
    cfg, risk = make_risk()
    spec = ContractSpec(underlying="2330", multiplier=100, margin_rate=0.135)
    risk.start_day(date(2026, 1, 5), 1_000_000)
    decision = risk.screen_entry(
        spec=spec,
        price=1500,
        stop_distance=10,  # 每口風險 10 × 100 = 1,000
        equity=1_000_000,
        margin_used=0,
        ts=datetime(2026, 1, 5, 9, 30, tzinfo=TAIPEI),
    )
    assert decision.approved
    # 風險預算 2% = 20,000 → 20 口；保證金上限 500,000 / 20,250 → 24 口；
    # 但 max_position_contracts = 2
    assert decision.qty == 2


def test_position_sizing_rejects_when_stop_too_wide():
    cfg, risk = make_risk()
    spec = ContractSpec(underlying="2330", multiplier=2000, margin_rate=0.135)
    risk.start_day(date(2026, 1, 5), 1_000_000)
    decision = risk.screen_entry(
        spec=spec,
        price=1500,
        stop_distance=30,  # 每口 60,000，超過 20,000 預算
        equity=1_000_000,
        margin_used=0,
        ts=datetime(2026, 1, 5, 9, 30, tzinfo=TAIPEI),
    )
    assert not decision.approved


def test_daily_loss_limit_halts_and_resets():
    cfg, risk = make_risk()
    risk.start_day(date(2026, 1, 5), 1_000_000)
    assert risk.should_halt(960_000) is False
    assert risk.should_halt(949_999) is True
    assert risk.halted is True
    risk.start_day(date(2026, 1, 6), 949_999)
    assert risk.halted is False


def test_session_window_and_entry_cutoff():
    cfg, risk = make_risk()
    assert risk.can_enter(datetime(2026, 1, 5, 8, 52, tzinfo=TAIPEI)) is False  # 開盤緩衝
    assert risk.can_enter(datetime(2026, 1, 5, 9, 0, tzinfo=TAIPEI)) is True
    assert risk.can_enter(datetime(2026, 1, 5, 13, 21, tzinfo=TAIPEI)) is False  # 收盤前
    assert risk.in_session(datetime(2026, 1, 5, 13, 29, tzinfo=TAIPEI)) is True
    assert risk.in_session(datetime(2026, 1, 5, 13, 31, tzinfo=TAIPEI)) is False


def test_stop_and_take_profit_levels():
    cfg, risk = make_risk()
    spec = ContractSpec(underlying="2330", multiplier=100, tick=1.0)
    stop, tp = risk.stop_levels(spec, 1500, True, 10, 20)
    assert stop == 1490 and tp == 1520
    stop, tp = risk.stop_levels(spec, 1500, False, 10, 20)
    assert stop == 1510 and tp == 1480


def test_exit_levels_stop_first_when_both_hit():
    cfg, risk = make_risk()
    pos = Position(symbol="2330", qty=1, avg_price=1500, multiplier=100,
                   stop_price=1490, take_profit_price=1520)
    bar = Bar("2330", datetime(2026, 1, 5, 9, 30, tzinfo=TAIPEI),
              open=1500, high=1530, low=1480, close=1500)
    price, reason = risk.exit_levels(pos, bar)
    assert reason == "stop" and price == 1490


def test_tick_exit_levels():
    cfg, risk = make_risk()
    pos = Position(symbol="2330", qty=-1, avg_price=1500, multiplier=100,
                   stop_price=1510, take_profit_price=1480)
    assert risk.tick_exit_levels(pos, 1512)[1] == "stop"
    assert risk.tick_exit_levels(pos, 1479)[1] == "take_profit"
    assert risk.tick_exit_levels(pos, 1495) is None


def test_account_gate_blocks_margin_call_and_stale():
    cfg, risk = make_risk()
    ts = datetime(2026, 1, 5, 9, 30, tzinfo=TAIPEI)
    healthy = AccountSnapshot(
        ts=ts,
        equity=1_000_000,
        available_margin=500_000,
        risk_indicator=250,
        source="shioaji",
        stale=False,
    )
    assert risk.check_account(healthy) == (True, "通過")

    margin_call = AccountSnapshot(
        ts=ts, equity=900_000, available_margin=0, margin_call=50_000
    )
    ok, reason = risk.check_account(margin_call)
    assert ok is False
    assert "margin_call" in reason

    stale = AccountSnapshot(ts=ts, equity=1_000_000, source="local_fallback", stale=True)
    ok, reason = risk.check_account(stale)
    assert ok is False
    assert "stale" in reason


def test_fixed_margin_sizing_uses_equity_percentage():
    cfg = make_config()
    cfg.risk.max_position_contracts = 20
    cfg.risk.sizing_mode = "fixed_margin"
    cfg.risk.fixed_margin_pct = 0.20
    risk = RiskManager(cfg.risk)
    spec = ContractSpec(underlying="2330", multiplier=100, margin_rate=0.135)

    decision = risk.screen_entry(
        spec=spec,
        price=1500,
        stop_distance=10,
        equity=1_000_000,
        margin_used=0,
        ts=datetime(2026, 1, 5, 9, 30, tzinfo=TAIPEI),
    )
    # 每口保證金 1500*100*0.135=20,250；200,000/20,250=9
    assert decision.approved
    assert decision.qty == 9

    cfg.risk.fixed_margin_pct = 0.30
    risk = RiskManager(cfg.risk)
    decision = risk.screen_entry(
        spec=spec,
        price=1500,
        stop_distance=10,
        equity=1_000_000,
        margin_used=0,
        ts=datetime(2026, 1, 5, 9, 30, tzinfo=TAIPEI),
    )
    assert decision.qty == 14


def test_risk_and_fixed_margin_can_differ():
    cfg = make_config()
    cfg.risk.max_position_contracts = 20
    risk = RiskManager(cfg.risk)
    spec = ContractSpec(underlying="2330", multiplier=100, margin_rate=0.135)
    kwargs = dict(
        spec=spec,
        price=1500,
        stop_distance=10,
        equity=1_000_000,
        margin_used=0,
        ts=datetime(2026, 1, 5, 9, 30, tzinfo=TAIPEI),
    )
    assert risk.screen_entry(**kwargs).qty == 20
    cfg.risk.sizing_mode = "fixed_margin"
    cfg.risk.fixed_margin_pct = 0.20
    fixed = RiskManager(cfg.risk).screen_entry(**kwargs)
    assert fixed.qty == 9
    assert "fixed_margin" in fixed.reason


def test_invalid_sizing_mode_rejected():
    with pytest.raises(Exception):
        RiskConfig(equity=1_000_000, sizing_mode="bad")
