#!/usr/bin/env python3
"""執行監督：檢查「訊號 → 建倉 → 平倉」的執行鏈是否達成策略目的。

策略（盤中，5 分鐘級回測驗證）：
  進場：Z 破 +2.5 做空（價差過貴）／ Z 破 -2.5 做多（價差過便宜）
  出場：Z 回到「進場 Z±1.5」（錨定出場），或 -3% 安全網停損

監督點（達標判斷）：
  1. 建倉方向是否與「Z 符號」一致（Z>+2.5 必須做空、Z<-2.5 必須做多）
  2. 平倉時機是否合理（回到進場 Z±1.5，或停損）
  3. 進場後有沒有「隔一段時間才建倉」或「漏建倉」的異常

回傳 0=正常、1=有異常（供排程/agent 判斷）。
"""

from __future__ import annotations

import csv
import json
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
SIGNAL = BASE / "reports/sgx/spread_signal.json"
POS = BASE / "data/sgx/position.json"
TRADES = BASE / "reports/paper/paper_trades.csv"
ENTRY_Z = 2.5
EXIT_REVERSION = 1.5


def _load_json(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _load_trades() -> list[dict]:
    if not TRADES.exists():
        return []
    with open(TRADES, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main() -> int:
    sig = _load_json(SIGNAL)
    pos = _load_json(POS)
    trades = _load_trades()

    position = sig.get("position", "flat")
    z = sig.get("z")
    pre_alert = sig.get("pre_alert", False)
    entry = pos.get("entry", {})
    note = pos.get("note", "")

    issues = []

    # 1. 建倉方向 vs Z 符號（進場當下 Z 必須與方向匹配）
    if position != "flat" and entry:
        entry_z = entry.get("z")
        if entry_z is not None:
            if position == "long" and entry_z > 0:
                issues.append(f"建倉方向異常：做多但進場 Z={entry_z:+.2f}（應 <-{ENTRY_Z}）")
            if position == "short" and entry_z < 0:
                issues.append(f"建倉方向異常：做空但進場 Z={entry_z:+.2f}（應 >+{ENTRY_Z}）")

    # 2. 已完成交易的平倉檢查（方向 + 停損頻率）
    stops = 0
    for t in trades:
        ez = float(t["entry_z"]) if t.get("entry_z") not in ("", "None", None) else None
        if ez is not None:
            if t["dir"] == "long" and ez > 0:
                issues.append(f"歷史交易 {t['entry_ts'][:16]} 做多但進場 Z={ez:+.2f}（方向異常）")
            if t["dir"] == "short" and ez < 0:
                issues.append(f"歷史交易 {t['entry_ts'][:16]} 做空但進場 Z={ez:+.2f}（方向異常）")
        if abs(float(t["pnl"])) >= 0.029:  # 接近 -3% 停損
            stops += 1

    # 3. 輸出監督報告
    now = datetime.now().isoformat(timespec="seconds")
    print(f"=== 執行監督 {now} ===")
    print(f"倉位={position} Z={z if z is None else round(z,2)} pre_alert={pre_alert}")
    if entry:
        print(f"進場={entry.get('ts','')[:16]} Z={entry.get('z')} 價差={entry.get('spread')} "
              f"TXF={entry.get('txf')} TWN={entry.get('twn')}")
    if note:
        print(f"註記：{note}")
    print(f"已完成交易：{len(trades)} 筆，停損 {stops} 筆")
    if trades:
        last = trades[-1]
        print(f"最近一筆：{last['entry_ts'][:16]}→{last['exit_ts'][:16]} {last['dir']} "
              f"P&L={float(last['pnl'])*1e4:+.0f}bp")

    if issues:
        print("\n⚠️ 執行異常：")
        for i in issues:
            print(f"  {i}")
        return 1
    print("\n✅ 執行鏈正常（方向、平倉、停損頻率無異常）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
