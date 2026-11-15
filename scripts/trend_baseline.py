#!/usr/bin/env python3
"""MTX 日線趨勢 baseline：Donchian / TSMOM / MA。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


def load_mtx() -> pd.DataFrame:
    df = pd.read_csv("data/finmind/market/MTX_front.csv", parse_dates=["date"]).sort_values("date")
    for col in ("open", "high", "low", "close"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["open", "high", "low", "close"]).set_index("date")
    df["ret"] = df["close"].pct_change().fillna(0.0)
    return df


def donchian_signals(df: pd.DataFrame, entry: int, exit: int) -> pd.Series:
    upper = df["high"].rolling(entry, min_periods=entry).max().shift(1)
    lower = df["low"].rolling(entry, min_periods=entry).min().shift(1)
    exit_low = df["low"].rolling(exit, min_periods=exit).min().shift(1)
    exit_high = df["high"].rolling(exit, min_periods=exit).max().shift(1)
    pos = 0
    out = []
    for i, (close, up, lo, xl, xh) in enumerate(zip(df["close"], upper, lower, exit_low, exit_high)):
        if pd.isna(up) or pd.isna(lo):
            out.append(0); continue
        if pos == 0:
            if close > up: pos = 1
            elif close < lo: pos = -1
        elif pos == 1:
            if close < xl: pos = 0
        elif pos == -1:
            if close > xh: pos = 0
        out.append(pos)
    return pd.Series(out, index=df.index, dtype=float)


def tsmom_signals(df: pd.DataFrame, lookback: int) -> pd.Series:
    ret = df["close"] / df["close"].shift(lookback) - 1
    return np.sign(ret).fillna(0.0)


def ma_signals(df: pd.DataFrame, fast: int, slow: int) -> pd.Series:
    f = df["close"].rolling(fast).mean()
    s = df["close"].rolling(slow).mean()
    return pd.Series(np.where(f > s, 1.0, np.where(f < s, -1.0, 0.0)), index=df.index)


def metrics(net: pd.Series) -> dict:
    eq = (1 + net).cumprod()
    years = len(net) / 252
    dd = eq / eq.cummax() - 1
    return {
        "days": len(net),
        "total_return": float(eq.iloc[-1] - 1),
        "cagr": float(eq.iloc[-1] ** (1 / years) - 1) if years > 0 and eq.iloc[-1] > 0 else np.nan,
        "sharpe": float(net.mean() / net.std(ddof=1) * np.sqrt(252)) if net.std(ddof=1) > 0 else 0.0,
        "max_drawdown": float(dd.min()),
    }


def run(df: pd.DataFrame, desired: pd.Series, cost_bps: float) -> pd.Series:
    pos = desired.shift(1).fillna(0.0)
    turnover = pos.diff().abs().fillna(pos.abs())
    cost = turnover * cost_bps / 10000.0
    return pos * df["ret"] - cost, pos


def main() -> int:
    df = load_mtx()
    strategies = {
        "donchian_20_10": donchian_signals(df, 20, 10),
        "donchian_55_20": donchian_signals(df, 55, 20),
        "tsmom_21": tsmom_signals(df, 21),
        "tsmom_63": tsmom_signals(df, 63),
        "tsmom_126": tsmom_signals(df, 126),
        "ma_20_60": ma_signals(df, 20, 60),
        "ma_50_200": ma_signals(df, 50, 200),
    }
    out = Path("reports/trend_baseline"); out.mkdir(parents=True, exist_ok=True)
    rows = []
    equity = pd.DataFrame(index=df.index)
    for name, desired in strategies.items():
        net, pos = run(df, desired, 2.0)
        m = metrics(net)
        m.update({"strategy": name, "exposure": float((pos != 0).mean())})
        rows.append(m)
        equity[name] = (1 + net).cumprod()
    # buy & hold
    bh = run(df, pd.Series(1.0, index=df.index), 0.0)
    m = metrics(bh[0]); m.update({"strategy": "buy_hold", "exposure": 1.0}); rows.append(m)
    result = pd.DataFrame(rows).sort_values("sharpe", ascending=False)
    result.to_csv(out / "metrics.csv", index=False, encoding="utf-8")
    equity.to_csv(out / "equity.csv", encoding="utf-8")

    # IS/OOS: 2015-2021 train, 2022-2026 test
    is_end = "2021-12-31"
    oos_rows = []
    for name, desired in strategies.items():
        net, _ = run(df, desired, 2.0)
        is_net = net.loc[:is_end]; oos_net = net.loc["2022-01-01":]
        oos_rows.append({"strategy": name, **{f"is_{k}": v for k, v in metrics(is_net).items()}, **{f"oos_{k}": v for k, v in metrics(oos_net).items()}})
    bh_net = df["ret"]
    oos_rows.append({"strategy": "buy_hold", **{f"is_{k}": v for k, v in metrics(bh_net.loc[:is_end]).items()}, **{f"oos_{k}": v for k, v in metrics(bh_net.loc["2022-01-01":]).items()}})
    oos = pd.DataFrame(oos_rows).sort_values("is_sharpe", ascending=False)
    oos.to_csv(out / "is_oos.csv", index=False, encoding="utf-8")
    print(result.to_string(index=False))
    print("\nIS/OOS")
    print(oos[["strategy", "is_cagr", "is_sharpe", "oos_cagr", "oos_sharpe", "oos_max_drawdown"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
