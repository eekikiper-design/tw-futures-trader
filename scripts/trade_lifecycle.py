#!/usr/bin/env python3
"""單筆期現套利「買進→持有→結算」資金變化模擬。

示範：1 口標準個股期貨(2000股) + 等值現貨，逐日 mark-to-market，
      展示「現貨帳面 vs 期貨現金」的錯配與保證金追繳風險。
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd


def simulate(symbol: str, entry_date: str, exit_date: str, multiplier: int = 2000,
             margin_rate: float = 0.135, buffer: float = 0.30) -> pd.DataFrame:
    front = pd.read_csv("data/taifex/front/front_month.csv", parse_dates=["date"], dtype={"symbol": str})
    spot = pd.read_csv(f"data/asof/prices_2015_2026/{symbol}.csv", parse_dates=["date"])[["date", "close"]].rename(columns={"close": "spot"})
    f = front[front.symbol == symbol][["date", "front_close"]]
    df = f.merge(spot, on="date").sort_values("date")
    df = df[(df.date >= entry_date) & (df.date <= exit_date)].reset_index(drop=True)
    if df.empty:
        print("無資料"); return pd.DataFrame()
    s0 = float(df.spot.iloc[0]); f0 = float(df.front_close.iloc[0])
    notional = multiplier * s0
    spot_capital = notional
    margin_deposit = notional * (margin_rate + buffer)
    maintenance = notional * margin_rate
    rows = []
    for i, r in df.iterrows():
        s, ff = float(r.spot), float(r.front_close)
        spot_pnl = (s - s0) * multiplier            # 現貨未實現（帳面，T+2 不能動）
        fut_pnl = -(ff - f0) * multiplier           # 期貨空單每日現金
        fut_equity = margin_deposit + fut_pnl        # 期貨帳戶淨值
        margin_call = fut_equity < maintenance
        total = (s0 * multiplier + spot_pnl) + fut_equity  # 總資產（含未實現）
        rows.append({
            "date": r.date.date(), "spot": round(s, 1), "fut": round(ff, 1),
            "basis%": round((ff - s) / s * 100, 3),
            "現貨未實現": round(spot_pnl, 0),
            "期貨累計現金": round(fut_pnl, 0),
            "期貨淨值": round(fut_equity, 0),
            "追繳?": "是" if margin_call else "",
            "總資產": round(total, 0),
        })
    out = pd.DataFrame(rows)
    out.to_csv("reports/trade_lifecycle.csv", index=False, encoding="utf-8")
    return out


def main() -> int:
    # 找一個實際的尖峰進場例子（2330）
    out = simulate("2330", "2026-10-01", "2026-10-20")
    if out.empty:
        return 1
    print("=== 2330 期現套利 逐日資金變化（2000股/口，保證金13.5%+30%緩衝）===")
    print(out.to_string(index=False))
    s0 = 2000 * out.spot.iloc[0]
    md = s0 * (0.135 + 0.30)
    print(f"\n進場：現貨占用 {s0:,.0f} + 期貨保證金 {md:,.0f} = 總占用 {s0+md:,.0f}")
    print("說明：現貨獲利『帳面』（T+2 不能動）、期貨虧損『每日現金扣款』→ 錯配")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
