#!/usr/bin/env python3
"""把目前最佳版回測轉成 BUY/SELL 持倉帳（研究用股票現貨等效）。"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

sys.path.insert(0, "scripts")
from regime_reentry import load_snapshots, target_at  # noqa: E402
from sector_stops import load_prices  # noqa: E402

INITIAL_CAPITAL = 1_000_000.0
COST_BPS = 5.0


@dataclass
class Position:
    symbol: str
    name: str
    shares: int
    entry_price: float
    entry_date: pd.Timestamp
    peak: float
    stop: float
    buy_cost: float


def load_names() -> dict:
    u = pd.read_csv("data/asof/universe.csv", dtype={"symbol": str})
    return dict(zip(u.symbol, u["name"]))


def build_schedule(dates, close, snapshots, snap_dates):
    sma20 = close.rolling(20, min_periods=10).mean()
    sma100 = close.rolling(100, min_periods=50).mean()
    bull = ((close > sma100) & (sma100 > sma100.shift(10))).shift(1).fillna(False).astype(bool)
    recovery = ((close > sma20) & ~((close > sma100) & (sma100 > sma100.shift(10)))).shift(1).fillna(False).astype(bool)
    normal = set(dates[::20])
    targets, exposures = {}, {}
    last = []
    for i, day in enumerate(dates):
        key = day.strftime("%Y-%m-%d")
        if bull.iloc[i]:
            if day in normal:
                last, _ = target_at(day, snap_dates, snapshots, last)
                targets[key] = last
                exposures[key] = 1.0
        elif recovery.iloc[i]:
            if day in normal:
                last, _ = target_at(day, snap_dates, snapshots, last)
                targets[key] = last
                exposures[key] = 0.5
        else:
            if last:
                targets[key] = []
                last = []
    return targets, exposures


def main() -> int:
    snapshots = load_snapshots("data/asof/asof_leaders_2015_2026.csv")
    snap_dates = pd.DatetimeIndex(sorted(snapshots))
    dates = pd.DatetimeIndex(pd.read_csv("data/finmind/market/TAIEX.csv", parse_dates=["date"])["date"])
    dates = dates[(dates >= "2015-01-05") & (dates <= "2026-11-13")].sort_values()
    taiex = pd.read_csv("data/finmind/market/TAIEX.csv", parse_dates=["date"]).set_index("date")["close"].reindex(dates).ffill()
    targets, exposures = build_schedule(dates, taiex, snapshots, snap_dates)
    symbols = sorted({s for v in snapshots.values() for s in v})
    prices = load_prices(Path("data/asof/prices_2015_2026"), symbols)
    names = load_names()

    cash = INITIAL_CAPITAL
    positions: dict[str, Position] = {}
    pending = None
    trades = []
    equity_rows = []
    for i, day in enumerate(dates):
        open_pending = pending
        # execute pending at open
        if open_pending is not None:
            target, exposure, signal_day = open_pending
            signal_key = signal_day.strftime("%Y-%m-%d")
            # sell not target
            for symbol in list(positions):
                if symbol not in target:
                    pos = positions.pop(symbol)
                    price = float(prices[symbol].loc[day, "open"]) if day in prices[symbol].index else pos.entry_price
                    proceeds = pos.shares * price
                    fee = proceeds * COST_BPS / 10000.0
                    cash += proceeds - fee
                    pnl = (price - pos.entry_price) * pos.shares - pos.buy_cost - fee
                    trades.append({
                        "side": "SELL", "symbol": symbol, "name": pos.name,
                        "signal_date": signal_key, "trade_date": day.strftime("%Y-%m-%d"),
                        "price": round(price, 2), "shares": pos.shares, "notional": round(proceeds, 0),
                        "reason": "rebalance_exit", "entry_date": pos.entry_date.strftime("%Y-%m-%d"),
                        "entry_price": round(pos.entry_price, 2), "holding_days": int((day - pos.entry_date).days),
                        "realized_pnl": round(pnl, 0), "return_pct": round(price / pos.entry_price - 1, 4),
                    })
            # buy target
            if target:
                n = len(target)
                for symbol in target:
                    if symbol in positions:
                        continue
                    if symbol not in prices or day not in prices[symbol].index:
                        continue
                    price = float(prices[symbol].loc[day, "open"])
                    if price <= 0:
                        continue
                    budget = min(cash, INITIAL_CAPITAL * exposure / n) if False else min(cash, (cash + sum(p.shares * float(prices[p.symbol].loc[day, "open"]) for p in positions.values())) * exposure / n)
                    shares = int(budget / price)
                    if shares <= 0:
                        continue
                    cost = shares * price * COST_BPS / 10000.0
                    cash -= shares * price + cost
                    pos = Position(symbol, names.get(symbol, symbol), shares, price, day, price, price * (1 - 0.12), cost)
                    positions[symbol] = pos
                    trades.append({
                        "side": "BUY", "symbol": symbol, "name": pos.name,
                        "signal_date": signal_key, "trade_date": day.strftime("%Y-%m-%d"),
                        "price": round(price, 2), "shares": shares, "notional": round(shares * price, 0),
                        "reason": "rebalance_entry", "entry_date": day.strftime("%Y-%m-%d"), "entry_price": round(price, 2),
                        "holding_days": 0, "realized_pnl": "", "return_pct": "",
                    })
            pending = None
        # stop check intraday
        for symbol in list(positions):
            pos = positions[symbol]
            if day not in prices[symbol].index:
                continue
            row = prices[symbol].loc[day]
            high = float(row["high"]); low = float(row["low"])
            pos.peak = max(pos.peak, high)
            pos.stop = max(pos.entry_price * 0.88, pos.peak * 0.88)
            if low <= pos.stop:
                exit_price = min(float(row["open"]), pos.stop) if float(row["open"]) < pos.stop else pos.stop
                proceeds = pos.shares * exit_price
                fee = proceeds * COST_BPS / 10000.0
                cash += proceeds - fee
                pnl = (exit_price - pos.entry_price) * pos.shares - pos.buy_cost - fee
                trades.append({
                    "side": "SELL", "symbol": symbol, "name": pos.name,
                    "signal_date": signal_key if open_pending is not None else day.strftime("%Y-%m-%d"), "trade_date": day.strftime("%Y-%m-%d"),
                    "price": round(exit_price, 2), "shares": pos.shares, "notional": round(proceeds, 0),
                    "reason": "trailing_stop", "entry_date": pos.entry_date.strftime("%Y-%m-%d"),
                    "entry_price": round(pos.entry_price, 2), "holding_days": int((day - pos.entry_date).days),
                    "realized_pnl": round(pnl, 0), "return_pct": round(exit_price / pos.entry_price - 1, 4),
                })
                positions.pop(symbol)
        # mark equity
        value = cash + sum(pos.shares * float(prices[symbol].loc[day, "close"]) for symbol, pos in positions.items() if day in prices[symbol].index)
        equity_rows.append({"date": day.strftime("%Y-%m-%d"), "equity": value, "cash": cash, "positions": len(positions)})
        # set pending for next day
        key = day.strftime("%Y-%m-%d")
        if key in targets and i + 1 < len(dates):
            pending = (targets[key], exposures.get(key, 1.0), day)

    out = Path("reports/trade_ledger"); out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(trades).to_csv(out / "trades_full.csv", index=False, encoding="utf-8")
    pd.DataFrame(equity_rows).to_csv(out / "equity.csv", index=False, encoding="utf-8")
    open_rows = []
    last_day = dates[-1]
    for symbol, pos in positions.items():
        px = float(prices[symbol].loc[last_day, "close"]) if last_day in prices[symbol].index else pos.entry_price
        open_rows.append({"symbol": symbol, "name": pos.name, "shares": pos.shares, "entry_date": pos.entry_date.strftime("%Y-%m-%d"), "entry_price": round(pos.entry_price, 2), "last_price": round(px, 2), "market_value": round(pos.shares * px, 0), "unrealized_pnl": round((px - pos.entry_price) * pos.shares, 0), "stop": round(pos.stop, 2)})
    pd.DataFrame(open_rows).to_csv(out / "open_positions.csv", index=False, encoding="utf-8")
    frame = pd.DataFrame(trades)
    frame.to_csv(out / "trades_full.csv", index=False, encoding="utf-8")
    sells = frame[frame.side == "SELL"]
    summary = [
        "# Trade Ledger",
        "",
        f"- Starting capital: {INITIAL_CAPITAL:,.0f} TWD",
        f"- Final equity: {equity_rows[-1]['equity']:,.0f} TWD",
        f"- Total return: {equity_rows[-1]['equity'] / INITIAL_CAPITAL - 1:.2%}",
        f"- Buys / Sells: {len(frame[frame.side == 'BUY'])} / {len(sells)}",
        f"- Realized PnL: {sells.realized_pnl.sum():,.0f} TWD",
        f"- Win rate: {(sells.realized_pnl > 0).mean():.2%}",
        f"- Average holding days: {sells.holding_days.mean():.1f}",
        f"- Stop exits: {(sells.reason == 'trailing_stop').sum()}",
        f"- Open positions at end: {len(open_rows)}",
        "",
        "> 研究用股票現貨等效部位；不是實際股票期貨口數。",
        "> 此帳為獨立現金/持股模擬，與 weight-based 回測不完全相同。",
        "",
        "## 最近 15 筆交易",
        "",
        "| Side | Symbol | Name | Signal | Trade | Price | Shares | Notional | Reason | Holding | PnL |",
        "|---|---|---|---|---|---:|---:|---:|---|---:|---:|",
    ]
    for _, r in frame.tail(15).iterrows():
        summary.append(f"| {r.side} | {r.symbol} | {r['name']} | {r.signal_date} | {r.trade_date} | {r.price} | {r.shares} | {r.notional:,.0f} | {r.reason} | {r.holding_days} | {r.realized_pnl if pd.notna(r.realized_pnl) else ''} |")
    (out / "summary.md").write_text("\n".join(summary) + "\n", encoding="utf-8")
    print("\n".join(summary[-20:]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
