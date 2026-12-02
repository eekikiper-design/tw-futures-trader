#!/usr/bin/env python3
"""檢核富台指（TWN）夜盤資料完整性 —— 資料任務的「驗收」步驟。

抓完資料「不能直接結束」，要跑本檢核，通過（PASS）才算完成。

檢查 data/sgx/twn/twn_1min.csv：
  1. 每個「已完成交易日」（不含今日）的最後一筆「應為 23:59」（含夜盤）
     → 若只到 13:50（yfinance 日盤 only）→ 夜盤缺漏 → FAIL
  2. 最近 N 個交易日是否有「缺日」

回傳：0 = PASS，1 = FAIL（可被排程 / 子代理 / CI 判斷）
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

TWN = Path("data/sgx/twn/twn_1min.csv")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=10, help="檢查最近幾個交易日（預設 10）")
    args = ap.parse_args()

    twn = pd.read_csv(TWN, parse_dates=["ts"])
    today = pd.Timestamp.now().normalize()
    days = sorted(twn["ts"].dt.normalize().unique())

    problems = []
    # 1. 已完成交易日（不含今日）「要有夜盤」：最後一筆應在 14:00 之後
    #    （夜盤 14:00~05:15；yfinance 只到日盤 13:50 → 最後一筆 hour <= 13 就是缺夜盤）
    for d in days:
        if d >= today:
            continue
        last = twn[twn["ts"].dt.normalize() == d]["ts"].max()
        if last.hour < 14:
            problems.append(f"{d.date()} 最後 {last.strftime('%H:%M')}（< 14:00，夜盤缺漏，疑似 yfinance 日盤 only）")

    # 2. 缺日檢查（最近 N 個交易日，排除今日）
    bdays = pd.bdate_range(end=today - pd.Timedelta(days=1), periods=args.days)
    for d in bdays:
        if d not in days:
            problems.append(f"{d.date()} 缺資料（交易日無資料）")

    print(f"富台指最後：{twn['ts'].max()}")

    if problems:
        print("FAIL：")
        for p in problems:
            print(f"  {p}")
        return 1
    print(f"PASS：富台指夜盤完整（近 {args.days} 個交易日無夜盤缺漏、無缺日）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
