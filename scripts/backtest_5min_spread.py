#!/usr/bin/env python3
"""台指期 vs 富台指「價差」5 分鐘級回測（盤中觸發）。

跟日線回測同一套 spread/Z 定義（w=0.25，日線 W10 baseline），
但把進出場放到「5 分鐘級」，驗證「盤中觸發」是否可行、門檻該設多高。

用法：
  ../.venv/bin/python scripts/backtest_5min_spread.py
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from twn_clean import clean_fake_ticks

W_COEF = 0.25      # 匯率加權（同 monitor / chart_spread）
WINDOW = 10        # baseline 滾動窗（日）
COST_BP = 6        # 來回成本（bp）
STOP_PCT = 0.03    # 安全網停損（-3%）
EXIT_REVERSION = 1.5  # 出場：即時 Z 收斂「實際進場 Z ± 1.5」（與 monitor_spread.py 一致）


def load_5min() -> tuple[pd.DataFrame, pd.Series, pd.Series, np.ndarray]:
    """載入 5 分鐘 TXF/TWN + 日線 baseline，回傳 (both, spread, z, daily_mean/std)。"""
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
    # 清潔假 tick（TWN 1 分跳但 TXF 沒同步 → 近月流動性異常）
    twn, _n_fake = clean_fake_ticks(twn, txf)
    # 排除凌晨盤（00:00~05:15）
    twn = twn[~((twn.index.hour < 5) | ((twn.index.hour == 5) & (twn.index.minute < 15)))]

    txf5 = txf.resample("5min").last().dropna()
    twn5 = twn.resample("5min").last().dropna()
    both = pd.concat([txf5, twn5], axis=1, join="inner").dropna()
    both.columns = ["txf", "twn"]

    # 匯率
    fx = pd.read_csv("data/sgx/usdtwd_full.csv", index_col=0, parse_dates=True)
    fx = fx.iloc[:, 0] if fx.ndim == 2 else fx
    fx.index = fx.index.tz_localize(None).normalize()

    # 換月日／近到期流動性異常日（TWN 接縫 → 極端 Z），日線 + 5 分鐘都排除
    # 優先讀 twn_roll_days.csv（detect_roll_days.py 產生，含 2024~2026 偵測）；無則退回 frontmonth.csv
    roll_path = Path("data/sgx/twn/twn_roll_days.csv")
    if roll_path.exists():
        roll_days = set(pd.read_csv(roll_path, parse_dates=["date"])["date"].dt.normalize())
    else:
        fm = pd.read_csv("data/sgx/twn/twn_frontmonth.csv", parse_dates=["date"]).set_index("date")["front_month"]
        roll_days = set(fm.index[fm != fm.shift(1)].normalize())
    both = both[~both.index.normalize().isin(roll_days)]

    # 日線 baseline（W10 rolling，shift 1）
    txf_d = txf.resample("D").last().dropna()
    twn_d = twn.resample("D").last().dropna()
    bd = pd.concat([txf_d, twn_d], axis=1, join="inner").dropna()
    bd.columns = ["txf", "twn"]
    bd = bd[~bd.index.normalize().isin(roll_days)]
    fx_b = bd.index.normalize().map(fx.reindex(bd.index.normalize().unique(), method="ffill")).values
    sp_d = np.log(bd.txf.values) - np.log(bd.twn.values) - W_COEF * np.log(fx_b)
    roll_mean = pd.Series(sp_d, index=bd.index).rolling(WINDOW).mean().shift(1)
    roll_std = pd.Series(sp_d, index=bd.index).rolling(WINDOW).std().shift(1)

    # 5 分鐘 spread + Z
    fx_5 = both.index.normalize().map(fx.reindex(both.index.normalize().unique(), method="ffill")).values
    sp5 = np.log(both.txf.values) - np.log(both.twn.values) - W_COEF * np.log(fx_5)
    daily_mean = roll_mean.reindex(both.index.normalize(), method="ffill").values
    daily_std = roll_std.reindex(both.index.normalize(), method="ffill").values
    z = (sp5 - daily_mean) / daily_std
    spread = pd.Series(sp5, index=both.index)
    return both, spread, z, daily_std


def run_backtest(spread: pd.Series, z: np.ndarray, entry_z: float,
                 exit_reversion: float = EXIT_REVERSION,
                 cost: float = COST_BP / 1e4, stop: float = STOP_PCT) -> dict:
    """盤中觸發回測：Z 破 ±entry_z 進場，即時 Z 收斂實際進場 Z ± exit_reversion 出場，或 -3% 停損。

    出場規則與 `monitor_spread.py` 一致（即時 Z 收斂進場 Z，非固定水位）。
    """
    z = np.asarray(z)
    n = len(z)
    trades = []
    state = 0  # 0=flat, 1=long, -1=short
    entry_spread = entry_i = None
    entry_zi = None
    for i in range(n):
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
                pnl = (exit_sp - entry_spread) - cost
                trades.append({"dir": "long", "entry_t": spread.index[entry_i],
                               "exit_t": spread.index[i], "pnl": pnl})
                state = 0
        elif state == -1:
            exit_sp = spread.iloc[i]
            if zi <= entry_zi - exit_reversion or (exit_sp - entry_spread) > stop:
                pnl = (entry_spread - exit_sp) - cost
                trades.append({"dir": "short", "entry_t": spread.index[entry_i],
                               "exit_t": spread.index[i], "pnl": pnl})
                state = 0
    return _metrics(trades)


def _metrics(trades: list) -> dict:
    if not trades:
        return {"n": 0, "win_rate": None, "avg_pnl": 0.0, "sum_pnl": 0.0,
                "pf": None, "max_dd": 0.0}
    pnls = [t["pnl"] for t in trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p <= 0]
    gross_win = sum(wins)
    gross_loss = -sum(losses)
    cum = np.cumsum(pnls)
    peak = np.maximum.accumulate(cum)
    dd = cum - peak
    return {
        "n": len(trades),
        "win_rate": len(wins) / len(trades),
        "avg_pnl": float(np.mean(pnls)),
        "sum_pnl": float(sum(pnls)),
        "pf": (gross_win / gross_loss) if gross_loss > 0 else None,
        "max_dd": float(dd.min()),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--entry", type=float, nargs="+", default=[2.5, 3, 3.5, 4])
    ap.add_argument("--exit-reversion", type=float, default=EXIT_REVERSION)
    ap.add_argument("--oos-start", default="2025-01-01")
    args = ap.parse_args()

    both, spread, z, _ = load_5min()
    is_mask = spread.index < args.oos_start
    oos_mask = spread.index >= args.oos_start

    print(f"資料：{spread.index.min()} ~ {spread.index.max()}，{len(spread)} 根 5 分鐘")
    print(f"IS（<{args.oos_start}）: {is_mask.sum()} 根 | OOS（>={args.oos_start}）: {oos_mask.sum()} 根")
    print(f"成本 {COST_BP}bp / 停損 {STOP_PCT*100:.0f}% / 出場 錨定進場Z±{args.exit_reversion}\n")

    print(f"{'entry_Z':>8} {'IS筆數':>6} {'IS勝率':>7} {'IS累計(bp)':>11} {'IS_PF':>7} {'IS_MDD':>7} | "
          f"{'OOS筆數':>7} {'OOS勝率':>8} {'OOS累計(bp)':>11} {'OOS_PF':>8} {'OOS_MDD':>8}")
    for ez in args.entry:
        r_is = run_backtest(spread[is_mask], z[is_mask], ez, args.exit_reversion)
        r_oos = run_backtest(spread[oos_mask], z[oos_mask], ez, args.exit_reversion)
        def fmt(r, k):
            return "-" if r[k] is None else f"{r[k]:.2f}"
        print(f"{ez:>8} {r_is['n']:>6} {fmt(r_is,'win_rate'):>7} {r_is['sum_pnl']*1e4:>11.0f} "
              f"{fmt(r_is,'pf'):>7} {r_is['max_dd']*1e4:>7.0f} | "
              f"{r_oos['n']:>7} {fmt(r_oos,'win_rate'):>8} {r_oos['sum_pnl']*1e4:>11.0f} "
              f"{fmt(r_oos,'pf'):>8} {r_oos['max_dd']*1e4:>8.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
