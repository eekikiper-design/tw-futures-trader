"""Paper 出場覆蓋層：即時停損 + ATR 移動停利 + 誤差平倉。

設計文件：docs/superpowers/specs/2026-11-26-paper-exit-overlay-design.md

純函式、不讀寫檔案，方便測試；由 ``scripts/paper_daily.py`` 呼叫。
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import pandas as pd

SIDE_SIGN = {"BUY": 1, "SELL": -1, "FLAT": 0}

REASON_STOP = "stop_loss"
REASON_TRAIL = "trail_take_profit"
REASON_BREAKEVEN = "breakeven_stop"
REASON_ROUNDING = "rounding_flat"


@dataclass(frozen=True)
class ExitConfig:
    stop_atr: float = 2.0
    trail_atr: float = 1.0
    arm_atr: float = 1.0
    breakeven_atr: float = 1.0
    lock_days: int = 2
    flat_fraction: float = 0.5
    cost_points: float = 13.0


@dataclass(frozen=True)
class ExitState:
    mfe_points: float = 0.0  # 最大有利幅（點，>=0）
    mae_points: float = 0.0  # 最大不利幅（點，>=0）
    trail_armed: bool = False
    lock_until: str | None = None  # 停損鎖定到期日（YYYY-MM-DD，含當日不鎖）


@dataclass(frozen=True)
class ExitDecision:
    exit: bool
    reason: str | None
    state: ExitState
    excursion: float
    entry_blocked: bool


def _next_lock_date(asof: str, lock_days: int) -> str:
    return (pd.Timestamp(asof) + pd.offsets.BDay(lock_days)).strftime("%Y-%m-%d")


def _is_locked(state: ExitState, asof: str) -> bool:
    return bool(state.lock_until) and asof < state.lock_until


def decide_exit(
    *,
    state: ExitState,
    side: str,
    entry: float | None,
    close: float,
    atr: float,
    raw_contracts: float,
    asof: str,
    cfg: ExitConfig | None = None,
) -> ExitDecision:
    """回傳當日是否應把部位收成 0，以及更新後的狀態。"""
    cfg = cfg or ExitConfig()
    sign = SIDE_SIGN.get(side, 0)
    locked = _is_locked(state, asof)
    has_position = sign != 0 and abs(raw_contracts) > 0 and bool(entry)

    if not has_position or atr <= 0:
        reset = ExitState(lock_until=state.lock_until)
        return ExitDecision(False, None, reset, 0.0, locked)

    excursion = (close - float(entry)) * sign
    mfe = max(state.mfe_points, excursion)
    mae = max(state.mae_points, -min(excursion, 0.0))
    new_state = replace(state, mfe_points=mfe, mae_points=mae)

    # 1) 即時停損
    if excursion <= -cfg.stop_atr * atr:
        stopped = ExitState(lock_until=_next_lock_date(asof, cfg.lock_days))
        return ExitDecision(True, REASON_STOP, stopped, excursion, _is_locked(stopped, asof))

    # 2) 保本停損：MFE 達門檻後，回到成本價就出（不讓獲利單變虧損單）
    if mfe >= cfg.breakeven_atr * atr and excursion <= 0.0:
        return ExitDecision(True, REASON_BREAKEVEN, ExitState(lock_until=state.lock_until), excursion, locked)

    # 3) 移動停利（MFE 達門檻才啟動）
    if mfe >= cfg.arm_atr * atr:
        new_state = replace(new_state, trail_armed=True)
    if new_state.trail_armed and (mfe - excursion) >= cfg.trail_atr * atr:
        return ExitDecision(True, REASON_TRAIL, ExitState(lock_until=state.lock_until), excursion, locked)

    # 4) 誤差平倉（小於半口且扣成本仍有利）
    if abs(raw_contracts) < cfg.flat_fraction and excursion >= cfg.cost_points:
        return ExitDecision(True, REASON_ROUNDING, ExitState(lock_until=state.lock_until), excursion, locked)

    return ExitDecision(False, None, new_state, excursion, locked)


def round_trip_cost_points(
    *,
    price: float,
    multiplier: float,
    commission_per_side: float,
    tax_rate: float,
    slippage_ticks: float,
    tick_points: float,
) -> float:
    """單口來回的交易成本，換算成指數點數。"""
    notional = price * multiplier
    fees = commission_per_side * 2
    tax = tax_rate * notional
    slip = slippage_ticks * tick_points * multiplier * 2
    return (fees + tax + slip) / multiplier


def atr_series(df: pd.DataFrame, window: int = 20) -> pd.Series:
    """日線 ATR(window)，df 需含 high/low/close。"""
    high, low, close = df["high"], df["low"], df["close"]
    tr = pd.concat(
        [high - low, (high - close.shift()).abs(), (low - close.shift()).abs()],
        axis=1,
    ).max(axis=1)
    return tr.rolling(window).mean()
