#!/usr/bin/env python3
"""價差回測（完整版）：訊號層 + 部位換算層。

在 `backtest_5min_spread.py` 的訊號回測（Δs 空間，單位 bp）上，加上：
  - 逐年報表（筆數／勝率／累計 bp／名目報酬 %／名目 TWD）
  - 換算層：1 bp ≈ 0.01% 名目報酬（名目 = 1 口 TXF ≈ NT$900 萬，見 docs/research/5min_spread_backtest_2026-12.md）
  - 1:18 MTWN 對沖的追蹤誤差提示（≈3–4%/年，見 CODE_MAP §8.3）

注意：這裡的報酬是「名目報酬」（相對 1 口 TXF 名目），不含保證金槓桿。
"""

from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

from backtest_5min_spread import COST_BP, EXIT_REVERSION, STOP_PCT, load_5min

NOTIONAL_TWD = 9_000_000   # 1 口 TXF 名目（台幣）
BP_TO_NOTIONAL = 1e-4      # 1 bp = 0.01% 名目
TRADING_DAYS = 252


def run_trades(spread: pd.Series, z: np.ndarray, entry_z: float,
               exit_reversion: float = EXIT_REVERSION, cost: float = COST_BP / 1e4,
               stop: float = STOP_PCT) -> list[dict]:
    """盤中觸發回測（出場即時 Z 收斂實際進場 Z ± exit_reversion，與 monitor_spread 一致）。"""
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


def daily_returns(spread: pd.Series, trades: list[dict], cost: float) -> pd.Series:
    """把交易轉成「每日 mark-to-market 報酬」（position×Δs，出場日扣成本）。

    回傳每日對數報酬（近似每日名目報酬），供年化/夏普/MDD 計算。
    """
    pos = pd.Series(0.0, index=spread.index)
    for t in trades:
        e, x = t["entry_t"], t["exit_t"]
        if e in pos.index and x in pos.index:
            pos.loc[e:x] = 1.0 if t["dir"] == "long" else -1.0
    dret = (pos.shift(1).fillna(0.0) * spread.diff()).resample("D").sum()
    for t in trades:
        ed = t["exit_t"].normalize()
        if ed in dret.index:
            dret.loc[ed] -= cost
    return dret.dropna()


def _summarize(trades: list[dict]) -> dict:
    if not trades:
        return {"n": 0, "win": None, "bp": 0.0, "pf": None, "mdd": 0.0}
    pnls = [t["pnl"] for t in trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p <= 0]
    gw, gl = sum(wins), -sum(losses)
    cum = np.cumsum(pnls)
    return {
        "n": len(trades), "win": len(wins) / len(trades),
        "bp": float(sum(pnls) * 1e4),
        "pf": (gw / gl) if gl > 0 else None,
        "mdd": float((cum - np.maximum.accumulate(cum)).min() * 1e4),
    }


def _risk_metrics(dret: pd.Series, cum_return: float) -> dict:
    """從每日報酬序列算：年化報酬(CAGR)、夏普、最大回撤。

    cum_return 為「累計名目報酬（小數）」，CAGR 用實際經過年數年化；
    夏普只用交易日（週一~五）的日報酬，週末零報酬不計入波動。
    """
    if dret.empty:
        return {"cagr": None, "sharpe": None, "mdd": 0.0}
    tr = dret[dret.index.day_of_week < 5]       # 交易日報酬（去週末）
    years = (dret.index[-1] - dret.index[0]).days / 365.25
    cagr = (1 + cum_return) ** (1 / years) - 1 if years > 0 and cum_return > -1 else None
    sharpe = float(tr.mean() / tr.std() * np.sqrt(TRADING_DAYS)) if tr.std() > 0 else None
    equity = (1 + dret).cumprod()
    mdd = float((equity / equity.cummax() - 1).min())
    return {"cagr": cagr, "sharpe": sharpe, "mdd": mdd}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--entry", type=float, default=3.0)
    ap.add_argument("--exit-reversion", type=float, default=EXIT_REVERSION)
    ap.add_argument("--oos-start", default="2025-01-01")
    args = ap.parse_args()

    both, spread, z, _ = load_5min()
    print(f"資料：{spread.index.min()} ~ {spread.index.max()}，{len(spread)} 根 5 分鐘")
    print(f"成本 {COST_BP}bp / 停損 {STOP_PCT*100:.0f}% / 出場 即時Z收斂進場Z±{args.exit_reversion} / "
          f"換算 1bp≈0.01% 名目（名目 NT${NOTIONAL_TWD/1e6:.0f}M）\n")

    # 全期（不分 IS/OOS）逐年
    trades = run_trades(spread, z, args.entry, args.exit_reversion)
    df = pd.DataFrame(trades)
    print(f"=== entry Z={args.entry} 全期逐年（2021–2026）===")
    print(f"{'年':>6} {'筆數':>5} {'勝率':>7} {'累計bp':>9} {'名目報酬%':>10} {'名目TWD':>12} {'PF':>6} {'MDD(bp)':>8}")
    total_bp = 0.0
    for year in range(2021, 2027):
        mask = df["entry_t"].dt.year == year
        sub = df[mask].to_dict("records")
        s = _summarize(sub)
        total_bp += s["bp"]
        notional_pct = s["bp"] * BP_TO_NOTIONAL * 100
        twd = s["bp"] * BP_TO_NOTIONAL * NOTIONAL_TWD
        win = "-" if s["win"] is None else f"{s['win']*100:.0f}%"
        pf = "-" if s["pf"] is None else f"{s['pf']:.2f}"
        print(f"{year:>6} {s['n']:>5} {win:>7} {s['bp']:>9.0f} {notional_pct:>9.2f}% "
              f"{twd:>10,.0f} {pf:>6} {s['mdd']:>8.0f}")

    s_all = _summarize(trades)
    win_all = "-" if s_all["win"] is None else f"{s_all['win']*100:.0f}%"
    pf_all = "-" if s_all["pf"] is None else f"{s_all['pf']:.2f}"
    print(f"{'全期':>6} {s_all['n']:>5} {win_all:>7} {s_all['bp']:>9.0f} "
          f"{s_all['bp']*BP_TO_NOTIONAL*100:>9.2f}% {s_all['bp']*BP_TO_NOTIONAL*NOTIONAL_TWD:>10,.0f} "
          f"{pf_all:>6} {s_all['mdd']:>8.0f}")

    # 全期風險指標（日 mark-to-market）
    dret = daily_returns(spread, trades, COST_BP / 1e4)
    rm = _risk_metrics(dret, s_all["bp"] * BP_TO_NOTIONAL)
    print(f"\n=== 全期風險指標（日 mark-to-market，{len(dret)} 個日曆日）===")
    print(f"  累計名目報酬  : {s_all['bp']*BP_TO_NOTIONAL*100:+.2f}%（6 年累計，非年化）")
    print(f"  年化報酬(CAGR) : {rm['cagr']*100:+.2f}%/年" if rm["cagr"] is not None else "  年化報酬(CAGR) : -")
    print(f"  夏普率         : {rm['sharpe']:.2f}")
    print(f"  最大回撤(MDD)  : {rm['mdd']*100:.2f}%（日淨值曲線）")

    # IS / OOS 對照
    print(f"\n=== IS/OOS（{args.oos_start} 切分）===")
    is_mask = spread.index < args.oos_start
    oos_mask = spread.index >= args.oos_start
    tr_is = run_trades(spread[is_mask], z[is_mask], args.entry, args.exit_reversion)
    tr_oos = run_trades(spread[oos_mask], z[oos_mask], args.entry, args.exit_reversion)
    for name, tr, mask in [("IS", tr_is, is_mask), ("OOS", tr_oos, oos_mask)]:
        r = _summarize(tr)
        dr = daily_returns(spread[mask], tr, COST_BP / 1e4)
        rm2 = _risk_metrics(dr, r["bp"] * BP_TO_NOTIONAL)
        win = "-" if r["win"] is None else f"{r['win']*100:.0f}%"
        pf = "-" if r["pf"] is None else f"{r['pf']:.2f}"
        cagr = "-" if rm2["cagr"] is None else f"{rm2['cagr']*100:+.1f}%/年"
        print(f"{name:>4}: {r['n']} 筆 | 勝率 {win} | 累計 {r['bp']:+.0f}bp = "
              f"{r['bp']*BP_TO_NOTIONAL*100:+.2f}% 名目 | 年化 {cagr} | 夏普 {rm2['sharpe']:.2f} "
              f"| PF {pf} | MDD {rm2['mdd']*100:.2f}%")

    print("\n⚠️ 名目報酬 = 相對 1 口 TXF 名目（NT$900 萬）的累計報酬；年化 = CAGR；"
          "夏普/回撤用日 mark-to-market 淨值曲線。實盤 1:18 MTWN 對沖還有 ~3–4%/年追蹤誤差"
          "（CODE_MAP §8.3），且不含保證金槓桿與兩腿費用差異。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
