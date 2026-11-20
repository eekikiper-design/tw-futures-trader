#!/usr/bin/env python3
"""FVG 缺口回補策略（個股期貨日內）。

規則：
1. 開盤第一小時（08:45-09:45）出現「多頭 FVG（看漲缺口）」
   （3 根 K 線，第 3 根低點 > 第 1 根高點）
2. 價格回補到「缺口上緣」→ 買進
3. 收盤平倉（無止損 / 無止利）

驗證結論（廣達期貨 2024-2026）：
- 「上緣買進 + 收盤平倉」優於「1:2 止損/止利」與「中間買進」
- 30 分鐘框架 PF 1.56、勝率 53%（未扣成本）
- 深回補（中間買進）反而變負 → 淺回補才是強勢
"""

from __future__ import annotations

import numpy as np
import pandas as pd

DAY_OPEN = 8 * 60 + 45    # 08:45 日盤開盤
DAY_CLOSE = 13 * 60 + 45  # 13:45 日盤收盤
SIGNAL_END = 9 * 60 + 45  # 09:45 第一小時結束


def aggregate(df1m: pd.DataFrame, minutes: int) -> pd.DataFrame:
    """1 分鐘 close 聚合成 N 分鐘 OHLC（高/低用 close 近似）。"""
    o = df1m.close.resample(f"{minutes}min").first()
    h = df1m.close.resample(f"{minutes}min").max()
    l = df1m.close.resample(f"{minutes}min").min()
    c = df1m.close.resample(f"{minutes}min").last()
    return pd.DataFrame({"open": o, "high": h, "low": l, "close": c}).dropna()


def run_strategy(
    df1m: pd.DataFrame,
    minutes: int = 30,
    entry_mode: str = "top",
    cost: float = 0.001,
    time_exit: bool = True,
) -> list[dict]:
    """執行 FVG 缺口回補策略，回傳交易紀錄。

    entry_mode: 'top'（缺口上緣買）或 'mid'（缺口中間買）
    cost: 來回摩擦成本（小數，0.001 = 0.1%）
    """
    d = aggregate(df1m, minutes)
    trades = []
    for day, g in d.groupby(d.index.date):
        H = g.high.values
        L = g.low.values
        C = g.close.values
        times = g.index
        n = len(g)
        for i in range(2, n):
            if times[i].hour * 60 + times[i].minute > SIGNAL_END:
                break
            if L[i] > H[i - 2]:  # 多頭 FVG
                bottom, top = H[i - 2], L[i]
                gap = top - bottom
                if gap <= 0:
                    continue
                ep = top if entry_mode == "top" else (top + bottom) / 2
                ent_i = None
                for j in range(i + 1, n):
                    if L[j] <= ep:
                        ent_i = j
                        break
                if ent_i is None:
                    break
                if time_exit:
                    exit_px = C[-1]
                else:
                    exit_px = ep  # 未實作止損/止利（預設收盤平倉）
                gross = (exit_px - ep) / ep
                net = gross - cost
                trades.append({
                    "date": day,
                    "entry": ep,
                    "exit": exit_px,
                    "gross": gross,
                    "net": net,
                    "gap_pct": gap / top,
                })
                break  # 每天第一筆
    return trades


def summarize(trades: list[dict]) -> dict:
    """彙整交易統計。"""
    if not trades:
        return {"n": 0}
    net = np.array([t["net"] for t in trades])
    gross = np.array([t["gross"] for t in trades])
    wins = net[net > 0]
    losses = net[net <= 0]
    pf = wins.sum() / abs(losses.sum()) if len(losses) and losses.sum() != 0 else float("inf")
    return {
        "n": len(net),
        "win_rate": float(np.mean(net > 0)),
        "avg_net": float(net.mean()),
        "sum_net": float(net.sum()),
        "sum_gross": float(gross.sum()),
        "pf": float(pf),
        "avg_gap": float(np.mean([t["gap_pct"] for t in trades])),
    }


if __name__ == "__main__":
    import sys
    sym = sys.argv[1] if len(sys.argv) > 1 else "2382"
    df = pd.read_csv(f"data/intraday/{sym}_fut_1min.csv", parse_dates=["time"])
    tmin = df.time.dt.hour * 60 + df.time.dt.minute
    df = df[(tmin >= DAY_OPEN) & (tmin <= DAY_CLOSE)].set_index("time")
    tr = run_strategy(df, minutes=30, entry_mode="top", cost=0.001)
    print(sym, summarize(tr))
