#!/usr/bin/env python3
"""驗證 paper 出場覆蓋層（停損 / ATR 移動停利 / 誤差平倉）。

設計：docs/superpowers/specs/2026-11-26-paper-exit-overlay-design.md

用法：
    python scripts/backtest_paper_exit.py                # IS 2015-2023（MTX 長歷史）+ OOS 2024-2026（TMF）
    python scripts/backtest_paper_exit.py --cliff        # 加跑參數懸崖檢查
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))

from trend_ensemble import donchian, load_mtx, ma, tsmom  # noqa: E402
from tw_futures.paper_exit import (  # noqa: E402
    ExitConfig,
    ExitState,
    atr_series,
    decide_exit,
    round_trip_cost_points,
)

CAPITAL = 2_000_000.0
MULT = 10.0
COMMISSION = 50.0
TAX = 0.00002
SLIP_TICKS = 1.0
TICK = 1.0
TARGET_VOL = 0.10

VARIANTS = {
    "baseline": dict(stop=False, trail=False, flat=False),
    "stop": dict(stop=True, trail=False, flat=False),
    "trail": dict(stop=False, trail=True, flat=False),
    "both": dict(stop=True, trail=True, flat=False),
    "both_flat": dict(stop=True, trail=True, flat=True),
    "breakeven": dict(stop=True, trail=False, flat=False, be=True),
    "be_only": dict(stop=False, trail=False, flat=False, be=True),
}


def targets(mtx: pd.DataFrame) -> pd.Series:
    comp = {
        "dc": donchian(mtx, 55, 20),
        "t63": tsmom(mtx, 63),
        "t126": tsmom(mtx, 126),
        "ma": ma(mtx, 20, 60),
    }
    signal = sum(comp.values()) / len(comp)
    vol = mtx.ret.rolling(20).std() * np.sqrt(252)
    scale = (TARGET_VOL / vol).clip(upper=1.0).shift(1).fillna(0.0)
    return (signal * scale).clip(-1, 1)


def simulate(mtx: pd.DataFrame, pos: pd.Series, flags: dict, cfg: ExitConfig) -> pd.DataFrame:
    atr = atr_series(mtx)
    # 依 variant 開關把規則「關掉」，而不是事後還原
    cfg = replace(
        cfg,
        stop_atr=cfg.stop_atr if flags["stop"] else 1e9,
        trail_atr=cfg.trail_atr if flags["trail"] else 1e9,
        arm_atr=cfg.arm_atr if flags["trail"] else 1e9,
        breakeven_atr=cfg.breakeven_atr if flags.get("be") else 1e9,
        flat_fraction=cfg.flat_fraction if flags["flat"] else 0.0,
        lock_days=cfg.lock_days if flags["stop"] else 0,
    )
    rows = []
    contracts = 0          # signed
    entry = None
    realized = 0.0
    costs = 0.0
    state = ExitState()
    for ts in mtx.index:
        close = float(mtx.at[ts, "close"])
        weight = float(pos.get(ts, 0.0) or 0.0)
        a = float(atr.get(ts, np.nan))
        cost_pts = round_trip_cost_points(
            price=close, multiplier=MULT, commission_per_side=COMMISSION,
            tax_rate=TAX, slippage_ticks=SLIP_TICKS, tick_points=TICK,
        )
        notional = close * MULT
        raw = abs(weight) * CAPITAL / notional if notional > 0 else 0.0
        want = int(round(raw))
        if raw > 0 and want == 0:
            want = 1  # 現行 paper 的下限規則
        side = "BUY" if weight > 0 else ("SELL" if weight < 0 else "FLAT")
        target_contracts = want if side != "FLAT" else 0
        reason = None

        if np.isfinite(a) and a > 0:
            decision = decide_exit(
                state=state,
                side=side,
                entry=entry if contracts != 0 else close,
                close=close,
                atr=a,
                raw_contracts=raw,
                asof=ts.strftime("%Y-%m-%d"),
                cfg=replace(cfg, cost_points=cost_pts),
            )
            state = decision.state
            reason = decision.reason
            if decision.exit or (decision.entry_blocked and contracts == 0):
                target_contracts = 0

        signed_target = target_contracts if side == "BUY" else (-target_contracts if side == "SELL" else 0)
        trade = signed_target - contracts
        if trade != 0:
            costs += abs(trade) * cost_pts * MULT
            if contracts != 0 and trade * contracts < 0:
                # 減碼或反向：只有被平掉的口數才算已實現
                closed = min(abs(trade), abs(contracts))
                direction = 1 if contracts > 0 else -1
                realized += (close - entry) * closed * direction * MULT
                remaining = abs(contracts) - closed
                if signed_target == 0 or remaining == 0:
                    entry = None if signed_target == 0 else close
                # 反向時剩下的新倉以當前價為成本
                if remaining == 0 and signed_target != 0:
                    entry = close
            elif contracts == 0:
                entry = close
            else:
                # 同向加碼：成本取加權平均
                entry = (entry * abs(contracts) + close * abs(trade)) / abs(signed_target)
            contracts = signed_target

        open_pnl = (close - entry) * contracts * MULT if contracts != 0 and entry is not None else 0.0
        equity = CAPITAL + realized - costs + open_pnl
        rows.append({"date": ts, "close": close, "weight": weight, "contracts": contracts,
                     "equity": equity, "realized": realized, "costs": costs, "exit_reason": reason})
    return pd.DataFrame(rows).set_index("date")


def metrics(df: pd.DataFrame) -> dict:
    eq = df["equity"]
    ret = eq.pct_change().fillna(0.0)
    n = len(eq)
    years = n / 252
    total = eq.iloc[-1] / CAPITAL - 1
    cagr = (eq.iloc[-1] / CAPITAL) ** (1 / years) - 1 if years > 0 else 0.0
    sharpe = ret.mean() / ret.std() * np.sqrt(252) if ret.std() > 0 else 0.0
    dd = (eq / eq.cummax() - 1).min()
    trades = int((df["contracts"].diff().fillna(df["contracts"]) != 0).sum())
    return {"total_return": total, "cagr": cagr, "sharpe": sharpe, "mdd": dd,
            "trades": trades, "costs_twd": float(df["costs"].iloc[-1]),
            "realized_twd": float(df["realized"].iloc[-1])}


def run_split(name: str, price_file: str, start: str, end: str, base_cfg: ExitConfig) -> pd.DataFrame:
    mtx = load_mtx(price_file)
    pos = targets(mtx)
    rows = []
    for vname, flags in VARIANTS.items():
        cfg = replace(base_cfg, stop_atr=base_cfg.stop_atr if flags["stop"] else 999.0,
                      trail_atr=base_cfg.trail_atr if flags["trail"] else 999.0)
        sim = simulate(mtx, pos, flags, cfg)
        seg = sim.loc[start:end]
        if seg.empty:
            continue
        m = metrics(seg)
        rows.append({"split": name, "variant": vname, **{k: round(v, 4) if isinstance(v, float) else v for k, v in m.items()}})
    return pd.DataFrame(rows)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--is-file", default="data/finmind/market/MTX_front.csv")
    ap.add_argument("--is-start", default="2015-01-01")
    ap.add_argument("--is-end", default="2023-12-31")
    ap.add_argument("--oos-file", default="data/taifex/index/TMF_rolladj.csv")
    ap.add_argument("--oos-start", default="2024-07-29")
    ap.add_argument("--oos-end", default="2026-11-26")
    ap.add_argument("--cliff", action="store_true")
    args = ap.parse_args()

    cfg = ExitConfig()
    frames = [
        run_split("IS", args.is_file, args.is_start, args.is_end, cfg),
        run_split("OOS", args.oos_file, args.oos_start, args.oos_end, cfg),
    ]
    out = pd.concat(frames, ignore_index=True)
    if args.cliff:
        for s in (1.5, 2.5):
            out = pd.concat([out, run_split(f"OOS_stop{s}", args.oos_file, args.oos_start, args.oos_end, replace(cfg, stop_atr=s))], ignore_index=True)
        for t in (0.75, 1.25):
            out = pd.concat([out, run_split(f"OOS_trail{t}", args.oos_file, args.oos_start, args.oos_end, replace(cfg, trail_atr=t))], ignore_index=True)
        for b in (0.75, 1.5):
            out = pd.concat([out, run_split(f"OOS_be{b}", args.oos_file, args.oos_start, args.oos_end, replace(cfg, breakeven_atr=b))], ignore_index=True)

    dest = ROOT / "reports" / "paper_exit"
    dest.mkdir(parents=True, exist_ok=True)
    out.to_csv(dest / "metrics.csv", index=False, encoding="utf-8")
    print(out.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
