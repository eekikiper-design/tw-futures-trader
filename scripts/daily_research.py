#!/usr/bin/env python3
"""日線 / 多標的 research harness（離線）。

目的：改變研究假設，从 5 分 K 單標的，改成：
- 日線（交易頻率低、成本占比低）
- 5 檔股票期貨 cross-sectional momentum / reversion
- MTX 市場濾網
- buy-and-hold / MTX trend 基準

注意：這是 research prototype，不是 production backtester。
- 以日收盤計算訊號，權重套用到下一個交易日報酬（避免 lookahead）。
- 成本以 turnover × cost_bps 扣除。
- 不處理契約乘數/保證金/rollover；先確認「毛報酬是否有 edge」。
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd


DEFAULT_UNIVERSE = ["2303", "2308", "2317", "2330", "2454"]


def load_daily(symbol: str, bars_dir: Path, start: date, end: date) -> pd.Series:
    path = bars_dir / f"{symbol}.csv"
    if not path.exists():
        raise FileNotFoundError(path)
    frame = pd.read_csv(path, usecols=["ts", "open", "high", "low", "close", "volume"])
    frame["ts"] = pd.to_datetime(frame["ts"])
    frame = frame[(frame.ts.dt.time >= pd.Timestamp("08:45").time()) & (frame.ts.dt.time <= pd.Timestamp("13:45").time())]
    frame = frame[(frame.ts.dt.date >= start) & (frame.ts.dt.date <= end)]
    frame["day"] = frame.ts.dt.date
    daily = frame.groupby("day").agg(
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
        bars=("close", "size"),
    )
    daily.index = pd.to_datetime(daily.index)
    # 早上資料不足的日子不納入（例如 2412 缺開盤）
    daily = daily[daily["bars"] >= 60]
    return daily["close"].astype(float)


def load_panel(bars_dir: Path, symbols: List[str], start: date, end: date) -> pd.DataFrame:
    series = {symbol: load_daily(symbol, bars_dir, start, end) for symbol in symbols}
    panel = pd.DataFrame(series).sort_index()
    panel = panel.dropna(how="any")
    if panel.empty:
        raise RuntimeError("no aligned daily closes")
    return panel


def stats(returns: pd.Series, weights: pd.DataFrame, turnover: pd.Series) -> Dict[str, float]:
    returns = returns.dropna()
    if returns.empty:
        return {}
    equity = (1.0 + returns).cumprod()
    n = len(returns)
    years = n / 252.0
    cagr = equity.iloc[-1] ** (1.0 / years) - 1.0 if years > 0 and equity.iloc[-1] > 0 else float("nan")
    vol = float(returns.std(ddof=1) * np.sqrt(252)) if n > 1 else 0.0
    sharpe = float(returns.mean() / returns.std(ddof=1) * np.sqrt(252)) if n > 1 and returns.std(ddof=1) > 0 else 0.0
    drawdown = equity / equity.cummax() - 1.0
    max_dd = float(drawdown.min())
    calmar = cagr / abs(max_dd) if max_dd < 0 and np.isfinite(cagr) else float("nan")
    exposure = float(weights.abs().sum(axis=1).mean()) if not weights.empty else 0.0
    ann_turnover = float(turnover.sum() / years) if years > 0 else 0.0
    return {
        "days": n,
        "cagr": cagr,
        "vol": vol,
        "sharpe": sharpe,
        "max_drawdown": max_dd,
        "calmar": calmar,
        "exposure": exposure,
        "ann_turnover": ann_turnover,
        "final_equity": float(equity.iloc[-1]),
    }


def run_weights(
    close: pd.DataFrame,
    mtx: pd.Series,
    target_fn,
    rebalance_every: int,
    cost_bps: float,
    warmup: int,
    allow_short: bool = False,
) -> Tuple[pd.Series, pd.DataFrame, pd.Series, int]:
    returns = close.pct_change().fillna(0.0)
    dates = close.index
    weights = pd.DataFrame(0.0, index=dates, columns=close.columns)
    turnover = pd.Series(0.0, index=dates)
    current = pd.Series(0.0, index=close.columns)
    portfolio = pd.Series(0.0, index=dates)
    rebalances = 0

    for i, day in enumerate(dates):
        if i >= warmup and (i - warmup) % rebalance_every == 0:
            history = close.iloc[: i + 1]
            target = target_fn(history, mtx.iloc[: i + 1])
            target = target.reindex(close.columns).fillna(0.0)
            if allow_short:
                gross = float(target.abs().sum())
                target = target / gross if gross > 0 else target
            else:
                target = target.clip(lower=0.0)
                target = target / target.sum() if target.sum() > 0 else target
            delta = target - current
            turnover.iloc[i] = float(delta.abs().sum())
            current = target
            weights.iloc[i] = current
            rebalances += 1
        else:
            weights.iloc[i] = current
        if i + 1 < len(dates):
            portfolio.iloc[i + 1] = float((current * returns.iloc[i + 1]).sum())
            portfolio.iloc[i + 1] -= float(turnover.iloc[i] * cost_bps / 10000.0)
    return portfolio, weights, turnover, rebalances


def xs_momentum(history: pd.DataFrame, mtx_history: pd.Series, lookback: int = 60, top_n: int = 2) -> pd.Series:
    score = history.iloc[-1] / history.iloc[-lookback] - 1.0 if len(history) > lookback else pd.Series(dtype=float)
    if score.empty or mtx_history.empty:
        return pd.Series(0.0, index=history.columns)
    market_ok = mtx_history.iloc[-1] > mtx_history.tail(100).mean()
    if not market_ok:
        return pd.Series(0.0, index=history.columns)
    score = score.dropna()
    picks = score[score > 0].nlargest(top_n)
    weights = pd.Series(0.0, index=history.columns)
    if not picks.empty:
        weights.loc[picks.index] = 1.0 / len(picks)
    return weights


def xs_reversion(history: pd.DataFrame, mtx_history: pd.Series, lookback: int = 5, top_n: int = 2) -> pd.Series:
    if len(history) <= max(lookback, 200) or mtx_history.empty:
        return pd.Series(0.0, index=history.columns)
    market_ok = mtx_history.iloc[-1] > mtx_history.tail(100).mean()
    if not market_ok:
        return pd.Series(0.0, index=history.columns)
    score = history.iloc[-1] / history.iloc[-lookback] - 1.0
    above_trend = history.iloc[-1] > history.tail(200).mean()
    candidates = score[(score < 0) & above_trend]
    picks = candidates.nsmallest(top_n)
    weights = pd.Series(0.0, index=history.columns)
    if not picks.empty:
        weights.loc[picks.index] = 1.0 / len(picks)
    return weights


def xs_long_short(history: pd.DataFrame, mtx_history: pd.Series, lookback: int = 60, top_n: int = 2) -> pd.Series:
    """Long top N / short bottom N，gross exposure = 1；用來測 cross-sectional alpha。"""
    if len(history) <= lookback:
        return pd.Series(0.0, index=history.columns)
    score = history.iloc[-1] / history.iloc[-lookback] - 1.0
    score = score.dropna()
    if len(score) < 2 * top_n:
        return pd.Series(0.0, index=history.columns)
    top = score.nlargest(top_n)
    bottom = score.nsmallest(top_n)
    weights = pd.Series(0.0, index=history.columns)
    weights.loc[top.index] = 1.0 / (2 * len(top))
    weights.loc[bottom.index] = -1.0 / (2 * len(bottom))
    return weights


def ts_momentum(history: pd.DataFrame, mtx_history: pd.Series) -> pd.Series:
    if len(history) < 200:
        return pd.Series(0.0, index=history.columns)
    last = history.iloc[-1]
    sma = history.tail(200).mean()
    ret = last / history.iloc[-50] - 1.0 if len(history) >= 50 else pd.Series(0.0, index=history.columns)
    selected = (last > sma) & (ret > 0)
    weights = pd.Series(0.0, index=history.columns)
    if selected.any():
        weights.loc[selected] = 1.0 / int(selected.sum())
    return weights


def mtx_trend(mtx_history: pd.Series) -> pd.Series:
    # 只做市場 timing benchmark；weights 由 caller 轉成 MTX 單一資產
    return pd.Series(dtype=float)


def build_report(rows: List[Dict[str, float]], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(rows)
    frame.to_csv(output_dir / "summary.csv", index=False, encoding="utf-8")
    lines = [
        "# Daily multi-symbol research",
        "",
        "| Strategy | Cost bps | CAGR | Vol | Sharpe | Max DD | Calmar | Exposure | Turnover |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        lines.append(
            "| {strategy} | {cost_bps:.0f} | {cagr:.2%} | {vol:.2%} | {sharpe:.2f} | "
            "{mdd:.2%} | {calmar} | {exposure:.0%} | {turnover:.1f} |".format(
                strategy=row["strategy"],
                cost_bps=row["cost_bps"],
                cagr=row["cagr"],
                vol=row["vol"],
                sharpe=row["sharpe"],
                mdd=row["max_drawdown"],
                calmar="—" if not np.isfinite(row["calmar"]) else f"{row['calmar']:.2f}",
                exposure=row["exposure"],
                turnover=row["ann_turnover"],
            )
        )
    lines += [
        "",
        "> 以日收盤訊號、下一交易日報酬計算；成本 = turnover × cost_bps。",
        "> 不含契約乘數、保證金、rollover；先看毛報酬是否有 edge。",
    ]
    (output_dir / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bars-dir", default="data/bars")
    parser.add_argument("--start", default="2023-01-03")
    parser.add_argument("--end", default="2026-11-12")
    parser.add_argument("--universe", default=",".join(DEFAULT_UNIVERSE))
    parser.add_argument("--cost-bps", default="0,5,10,20")
    parser.add_argument("--output", default="reports/daily_research")
    args = parser.parse_args()

    symbols = [s.strip() for s in args.universe.split(",") if s.strip()]
    costs = [float(x) for x in args.cost_bps.split(",") if x.strip()]
    start = date.fromisoformat(args.start)
    end = date.fromisoformat(args.end)
    bars_dir = Path(args.bars_dir)

    close = load_panel(bars_dir, symbols, start, end)
    mtx = load_daily("MTX", bars_dir, start, end).reindex(close.index).ffill()
    if mtx.isna().all():
        mtx = pd.Series(1.0, index=close.index)

    strategies = {
        "xs_momentum_60d_top2": lambda h, m: xs_momentum(h, m, 60, 2),
        "xs_long_short_60d_top2": lambda h, m: xs_long_short(h, m, 60, 2),
        "xs_reversion_5d_top2": lambda h, m: xs_reversion(h, m, 5, 2),
        "ts_momentum_50d": lambda h, m: ts_momentum(h, m),
    }
    allow_short = {"xs_long_short_60d_top2": True}
    rows: List[Dict[str, float]] = []
    for name, fn in strategies.items():
        rebalance = 5 if "reversion" in name else 21
        warmup = 200
        for cost in costs:
            port, weights, turnover, rebalances = run_weights(
                close, mtx, fn, rebalance_every=rebalance, cost_bps=cost, warmup=warmup,
                allow_short=allow_short.get(name, False),
            )
            result = stats(port, weights, turnover)
            result.update({"strategy": name, "cost_bps": cost, "rebalances": rebalances})
            rows.append(result)

    # benchmarks
    returns = close.pct_change().fillna(0.0)
    bh = returns.mean(axis=1)
    bh_weights = pd.DataFrame(1.0 / len(close.columns), index=close.index, columns=close.columns)
    bh_turnover = pd.Series(0.0, index=close.index)
    for cost in costs:
        # buy-and-hold 只在第一天建立，不重複扣成本
        result = stats(bh, bh_weights, bh_turnover)
        result.update({"strategy": "buy_hold_equal_weight", "cost_bps": cost, "rebalances": 1})
        rows.append(result)

    mtx_ret = mtx.pct_change().fillna(0.0)
    mtx_signal = (mtx > mtx.rolling(100).mean()).astype(float).shift(1).fillna(0.0)
    mtx_port = mtx_signal * mtx_ret
    mtx_weights = pd.DataFrame({"MTX": mtx_signal}, index=close.index)
    mtx_turnover = mtx_signal.diff().abs().fillna(0.0)
    for cost in costs:
        result = stats(mtx_port, mtx_weights, mtx_turnover)
        result.update({"strategy": "mtx_trend_100d", "cost_bps": cost, "rebalances": int(mtx_turnover.gt(0).sum())})
        rows.append(result)

    output_dir = Path(args.output) / f"{start}_{end}_{len(symbols)}syms"
    build_report(rows, output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
