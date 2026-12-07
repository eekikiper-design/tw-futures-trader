#!/usr/bin/env python3
"""live vs 回測 績效比對：檢查 paper 實測是否「貼近」5 分鐘級回測的期望。

回測期望（docs/research/5min_spread_backtest_2026-12.md，進 2.5/回歸 1.5）：
  全期 286 筆、勝率 84%、累計 +6101bp；OOS 107 筆、勝率 89%。
  成本後平均每筆 ~+20bp。

比對規則（樣本夠多才判）：
  - 勝率 < 60%（>=20 筆）→ 偏離（回測 84-89%）
  - 累計 P&L <= 0（>=10 筆）→ 偏離（期望為正）
  - 停損頻率 > 30%（>=20 筆）→ 偏離（回測停損少見）

回傳 0=貼近、1=偏離。
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
SUMMARY = BASE / "reports/paper/paper_summary.json"
TRADES = BASE / "reports/paper/paper_trades.csv"


def main() -> int:
    try:
        s = json.loads(SUMMARY.read_text(encoding="utf-8"))
    except Exception:
        print("無 paper_summary.json（尚未有交易）")
        return 0

    trades = []
    if TRADES.exists():
        with open(TRADES, encoding="utf-8") as f:
            trades = list(csv.DictReader(f))

    n = s.get("trades", 0)
    wr = s.get("win_rate")
    cum = s.get("cum_pnl", 0.0)
    stops = sum(1 for t in trades if t.get("reason") == "stop")

    print(f"=== live vs 回測比對 ===")
    print(f"完成交易：{n} 筆｜勝率 {f'{wr*100:.0f}%' if wr is not None else '-'}｜"
          f"累計 {cum*1e4:+.0f}bp｜停損 {stops} 筆")

    issues = []
    if n >= 20 and wr is not None and wr < 0.60:
        issues.append(f"勝率 {wr*100:.0f}% 低於回測期望 84-89%（樣本 {n}）")
    if n >= 10 and cum <= 0:
        issues.append(f"累計 P&L {cum*1e4:+.0f}bp 為負（回測期望為正）")
    if n >= 20 and stops / n > 0.30:
        issues.append(f"停損頻率 {stops/n*100:.0f}% 過高（回測停損少見）")

    if n < 10:
        print(f"樣本 {n} 筆 < 10，暫不判定（資料累積中）")
        return 0
    if issues:
        print("\n⚠️ 偏離回測：")
        for i in issues:
            print(f"  {i}")
        return 1
    print("\n✅ 貼近回測期望")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
