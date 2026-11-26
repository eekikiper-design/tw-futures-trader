import pytest

from tw_futures.paper_exit import (
    ExitConfig,
    ExitState,
    decide_exit,
    round_trip_cost_points,
)

ATR = 1000.0
ENTRY = 30_000.0


def _decide(*, side="SELL", close, raw=1.0, state=None, asof="2026-11-26", cfg=None):
    return decide_exit(
        state=state or ExitState(),
        side=side,
        entry=ENTRY,
        close=close,
        atr=ATR,
        raw_contracts=raw,
        asof=asof,
        cfg=cfg or ExitConfig(stop_atr=2.0, trail_atr=1.0, arm_atr=1.0, lock_days=2, flat_fraction=0.5, cost_points=13.0),
    )


def test_stop_loss_triggers_at_two_atr_adverse():
    # SELL：價格上漲 2,000 點 = 不利 2 ATR
    d = _decide(close=ENTRY + 2 * ATR)
    assert d.exit is True
    assert d.reason == "stop_loss"
    assert d.state.lock_until is not None


def test_stop_loss_not_triggered_just_below():
    d = _decide(close=ENTRY + 1.9 * ATR)
    assert d.exit is False
    assert d.reason is None


def test_trailing_take_profit_after_giveback():
    # SELL：先有利 1.5 ATR（close=28,500），再回吐 1 ATR（close=29,500）
    first = _decide(close=ENTRY - 1.5 * ATR)
    assert first.state.trail_armed is True
    second = _decide(close=ENTRY - 0.5 * ATR, state=first.state)
    assert second.exit is True
    assert second.reason == "trail_take_profit"


def test_trailing_not_armed_before_one_atr():
    # 有利 0.9 ATR 後回吐超過 1 ATR，但未達啟動門檻 → 不得出場
    first = _decide(close=ENTRY - 0.9 * ATR)
    assert first.state.trail_armed is False
    second = _decide(close=ENTRY + 0.1 * ATR, state=first.state)
    assert second.exit is False


def test_rounding_flat_only_when_profitable_after_cost():
    # 目標 0.4 口、有利 100 點 > 成本 13 點 → 平倉
    win = _decide(close=ENTRY - 100, raw=0.4)
    assert win.exit is True
    assert win.reason == "rounding_flat"
    # 同樣 0.4 口但不利 5 點 < 成本 → 不平倉（等停損或轉有利）
    loss = _decide(close=ENTRY + 5, raw=0.4)
    assert loss.exit is False


def test_partial_size_above_half_lot_keeps_position():
    d = _decide(close=ENTRY - 100, raw=0.6)
    assert d.exit is False


def test_lockout_blocks_entry_for_two_business_days():
    d = _decide(close=ENTRY + 2 * ATR, asof="2026-11-26")
    assert d.state.lock_until == "2026-11-30"  # 2 個營業日
    assert d.entry_blocked is True
    # 同一天再跑仍鎖定
    assert _decide(close=ENTRY - 100, state=d.state, asof="2026-11-30").entry_blocked is False
    assert _decide(close=ENTRY - 100, state=d.state, asof="2026-11-27").entry_blocked is True


def test_flat_position_resets_state():
    state = ExitState(mfe_points=500, mae_points=100, trail_armed=True)
    d = _decide(side="FLAT", close=ENTRY, raw=0.0, state=state)
    assert d.exit is False
    assert d.state.mfe_points == 0.0
    assert d.state.mae_points == 0.0
    assert d.state.trail_armed is False


def test_buy_side_mirrors_sell():
    # BUY：價格下跌 2 ATR = 不利
    d = decide_exit(
        state=ExitState(), side="BUY", entry=ENTRY, close=ENTRY - 2 * ATR, atr=ATR,
        raw_contracts=1.0, asof="2026-11-26", cfg=ExitConfig(),
    )
    assert d.exit is True and d.reason == "stop_loss"


def test_round_trip_cost_points_covers_fees_tax_slippage():
    # 50/邊 × 2 + 稅 0.00002×名目 + 1 tick×2
    pts = round_trip_cost_points(
        price=30_000, multiplier=10, commission_per_side=50, tax_rate=0.00002,
        slippage_ticks=1, tick_points=1.0,
    )
    # 100 TWD 手續費 + 6 TWD 稅 + 20 TWD 滑價 = 126 TWD → 12.6 點
    assert pts == pytest.approx(12.6, abs=1e-6)


def test_breakeven_stop_after_mfe_threshold():
    # MFE 1.2 ATR 後回到成本價 → 保本出場
    first = _decide(close=ENTRY - 1.2 * ATR)
    assert first.exit is False
    second = _decide(close=ENTRY + 1, state=first.state)
    assert second.exit is True
    assert second.reason == "breakeven_stop"


def test_breakeven_not_active_before_threshold():
    # MFE 只有 0.8 ATR，回到成本價不出場
    first = _decide(close=ENTRY - 0.8 * ATR)
    second = _decide(close=ENTRY + 1, state=first.state)
    assert second.exit is False


def test_breakeven_disabled_by_large_atr():
    cfg = ExitConfig(stop_atr=2.0, trail_atr=1e9, arm_atr=1e9, breakeven_atr=1e9)
    first = _decide(close=ENTRY - 1.2 * ATR, cfg=cfg)
    assert first.exit is False
    second = _decide(close=ENTRY + 1, state=first.state, cfg=cfg)
    assert second.exit is False
