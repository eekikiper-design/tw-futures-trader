#!/usr/bin/env python3
"""對比「即時 Z」vs「鎖住 Z」策略回測（避免策略錯誤）。

- 即時 Z：進場後出場 Z 用「每天 rolling」的 mean/std（現有 backtest 行為）。
- 鎖住 Z：進場後出場 Z 用「進場那天」的 mean/std（現行 monitor_spread 實盤行為）。
"""
from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

from backtest_5min_spread import (
    COST_BP,
    EXIT_REVERSION,
    STOP_PCT,
    W_COEF,
    WINDOW,
    clean_fake_ticks,
)


def load_data():
    """複製 backtest_5min_spread.load_5min，但額外回傳 daily_mean。"""
    txf = pd.concat([
        pd.read_csv("data/intraday/TXF_1min_ext.csv", parse_dates=["time"]).set_index("time")["close"],
        pd.read_csv("data/intraday/TXF_1min.csv", parse_dates=["time"]).set_index("time")["close"],
    ])
    txf = txf[~txf.index.duplicated(keep="last")].sort_index()
    twn = pd.concat([
        pd.read_csv("data/sgx/twn/twn_1min_ext.csv", parse_dates=["ts"]).set_index("ts")["close"],
        pd.read_csv("data/sgx/twn/twn_1min.csv", parse_dates=["ts"]).set_index("ts")["close"],
    ])
    twn = twn[~twn.index.duplicated(keep="last")].sort_index()
    twn, _ = clean_fake_ticks(twn, txf)
    twn = twn[~((twn.index.hour < 5) | ((twn.index.hour == 5) & (twn.index.minute < 15)))]

    txf5 = txf.resample("5min").last().dropna()
    twn5 = twn.resample("5min").last().dropna()
    both = pd.concat([txf5, twn5], axis=1, join="inner").dropna()
    both.columns = ["txf", "twn"]

    fx = pd.read_csv("data/sgx/usdtwd_full.csv", index_col=0, parse_dates=True)
    fx = fx.iloc[:, 0] if fx.ndim == 2 else fx
    fx.index = fx.index.tz_localize(None).normalize()

    roll_path = "data/sgx/twn/twn_roll_days.csv"
    if pd.io.common.file_exists(roll_path):
        roll_days = set(pd.read_csv(roll_path, parse_dates=["date"])["date"].dt.normalize())
    else:
        fm = pd.read_csv("data/sgx/twn/twn_frontmonth.csv", parse_dates=["date"]).set_index("date")["front_month"]
        roll_days = set(fm.index[fm != fm.shift(1)].normalize())
    both = both[~both.index.normalize().isin(roll_days)]

    txf_d = txf.resample("D").last().dropna()
    twn_d = twn.resample("D").last().dropna()
    bd = pd.concat([txf_d, twn_d], axis=1, join="inner").dropna()
    bd.columns = ["txf", "twn"]
    bd = bd[~bd.index.normalize().isin(roll_days)]
    fx_b = bd.index.normalize().map(fx.reindex(bd.index.normalize().unique(), method="ffill")).values
    sp_d = np.log(bd.txf.values) - np.log(bd.twn.values) - W_COEF * np.log(fx_b)
    roll_mean = pd.Series(sp_d, index=bd.index).rolling(WINDOW).mean().shift(1)
    roll_std = pd.Series(sp_d, index=bd.index).rolling(WINDOW).std().shift(1)

    fx_5 = both.index.normalize().map(fx.reindex(both.index.normalize().unique(), method="ffill")).values
    sp5 = np.log(both.txf.values) - np.log(both.twn.values) - W_COEF * np.log(fx_5)
    daily_mean = roll_mean.reindex(both.index.normalize(), method="ffill").values
    daily_std = roll_std.reindex(both.index.normalize(), method="ffill").values
    z = (sp5 - daily_mean) / daily_std
    spread = pd.Series(sp5, index=both.index)
    return spread, z, daily_mean, daily_std


def run_instant(spread, z, entry_z, exit_reversion, cost, stop):
    """即時 Z：出場用 rolling z（現有 backtest）。"""
    z = np.asarray(z)
    trades = []
    state = 0
    entry_spread = entry_i = None
    entry_zi = None
    for i in range(len(z)):
        zi = z[i]
        if not np.isfinite(zi):
            continue
        if state == 0:
            if zi < -entry_z:
                state = 1; entry_spread = spread.iloc[i]; entry_i = i; entry_zi = zi
            elif zi > entry_z:
                state = -1; entry_spread = spread.iloc[i]; entry_i = i; entry_zi = zi
        elif state == 1:
            exit_sp = spread.iloc[i]
            if zi >= entry_zi + exit_reversion or (entry_spread - exit_sp) > stop:
                trades.append({"dir": "long", "entry_t": spread.index[entry_i],
                               "exit_t": spread.index[i], "pnl": (exit_sp - entry_spread) - cost})
                state = 0
        elif state == -1:
            exit_sp = spread.iloc[i]
            if zi <= entry_zi - exit_reversion or (exit_sp - entry_spread) > stop:
                trades.append({"dir": "short", "entry_t": spread.index[entry_i],
                               "exit_t": spread.index[i], "pnl": (entry_spread - exit_sp) - cost})
                state = 0
    return trades


def run_locked(spread, z, daily_mean, daily_std, entry_z, exit_reversion, cost, stop):
    """鎖住 Z：進場後出場 Z 用進場那天的 mean/std。"""
    z = np.asarray(z)
    trades = []
    state = 0
    entry_spread = entry_i = None
    entry_zi = entry_mean = entry_std = None
    for i in range(len(z)):
        zi = z[i]
        if not np.isfinite(zi):
            continue
        if state == 0:
            if zi < -entry_z:
                state = 1; entry_spread = spread.iloc[i]; entry_i = i; entry_zi = zi
                entry_mean = daily_mean[i]; entry_std = daily_std[i]
            elif zi > entry_z:
                state = -1; entry_spread = spread.iloc[i]; entry_i = i; entry_zi = zi
                entry_mean = daily_mean[i]; entry_std = daily_std[i]
        elif state == 1:
            exit_sp = spread.iloc[i]
            zl = (exit_sp - entry_mean) / entry_std
            if zl >= entry_zi + exit_reversion or (entry_spread - exit_sp) > stop:
                trades.append({"dir": "long", "entry_t": spread.index[entry_i],
                               "exit_t": spread.index[i], "pnl": (exit_sp - entry_spread) - cost})
                state = 0
        elif state == -1:
            exit_sp = spread.iloc[i]
            zl = (exit_sp - entry_mean) / entry_std
            if zl <= entry_zi - exit_reversion or (exit_sp - entry_spread) > stop:
                trades.append({"dir": "short", "entry_t": spread.index[entry_i],
                               "exit_t": spread.index[i], "pnl": (entry_spread - exit_sp) - cost})
                state = 0
    return trades


def summarize(trades, spread):
    if not trades:
        return {"n": 0, "win": None, "bp": 0.0, "pf": None, "mdd": 0.0, "avg_hold_h": None}
    pnls = [t["pnl"] for t in trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p <= 0]
    gw, gl = sum(wins), -sum(losses)
    cum = np.cumsum(pnls)
    holds = [(t["exit_t"] - t["entry_t"]).total_seconds() / 3600 for t in trades]
    return {
        "n": len(trades),
        "win": len(wins) / len(trades),
        "bp": float(sum(pnls) * 1e4),
        "pf": (gw / gl) if gl > 0 else None,
        "mdd": float((cum - np.maximum.accumulate(cum)).min() * 1e4),
        "avg_hold_h": float(np.mean(holds)),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--entry", type=float, default=2.0)
    ap.add_argument("--exit-reversion", type=float, default=EXIT_REVERSION)
    args = ap.parse_args()

    spread, z, daily_mean, daily_std = load_data()
    cost = COST_BP / 1e4
    stop = STOP_PCT
    print(f"資料：{spread.index.min()} ~ {spread.index.max()}，{len(spread)} 根 5 分鐘")
    print(f"entry |Z|={args.entry}、出場收斂 {args.exit_reversion}、成本 {COST_BP}bp、停損 {stop*100:.0f}%\n")

    t_inst = run_instant(spread, z, args.entry, args.exit_reversion, cost, stop)
    t_lock = run_locked(spread, z, daily_mean, daily_std, args.entry, args.exit_reversion, cost, stop)

    s_inst = summarize(t_inst, spread)
    s_lock = summarize(t_lock, spread)

    def fmt(s):
        win = "-" if s["win"] is None else f"{s['win']*100:.0f}%"
        pf = "-" if s["pf"] is None else f"{s['pf']:.2f}"
        hold = "-" if s["avg_hold_h"] is None else f"{s['avg_hold_h']:.1f}h"
        return f"{s['n']:>5} | {win:>6} | {s['bp']:>9.0f} | {pf:>6} | {s['mdd']:>8.0f} | {hold:>9}"

    print(f"{'策略':<12} {'筆數':>5} | {'勝率':>6} | {'累計bp':>9} | {'PF':>6} | {'MDD(bp)':>8} | {'平均持倉':>9}")
    print(f"{'即時 Z':<12} {fmt(s_inst)}")
    print(f"{'鎖住 Z':<12} {fmt(s_lock)}")
    print()

    # 比較差異
    dn = s_lock["n"] - s_inst["n"]
    dbp = s_lock["bp"] - s_inst["bp"]
    print(f"鎖住 Z 相較即時 Z：筆數 {dn:+d}、累計 {dbp:+.0f} bp、平均持倉 "
          f"{(s_lock['avg_hold_h'] or 0) - (s_inst['avg_hold_h'] or 0):+.1f} h")


if __name__ == "__main__":
    main()
