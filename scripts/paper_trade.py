#!/usr/bin/env python3
"""Paper 交易記錄：追蹤「監測」階段的模擬倉位，記錄每筆完成交易的進出場 + P&L。

讀取：
  - data/sgx/position.json（監控的 paper 倉位：state / entry.spread / entry.z）
  - reports/paper/paper_state.json（上次狀態，追蹤進出場轉折）

輸出：
  - reports/paper/paper_trades.csv（完成交易：進場/出場/方向/原因/價差P&L/台幣P&L）
  - reports/paper/paper_daily.csv（每日快照：倉位/價差/浮盈）
  - reports/paper/paper_summary.json（統計：筆數/勝率/累計P&L/最大回撤）

用法：python scripts/paper_trade.py
"""

from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

POS = Path("data/sgx/position.json")
STATE = Path("reports/paper/paper_state.json")
TRADES = Path("reports/paper/paper_trades.csv")
DAILY = Path("reports/paper/paper_daily.csv")
SUMMARY = Path("reports/paper/paper_summary.json")

TXF_NOTIONAL = 9_000_000  # 台指期 1 口名目（台股 45000 × 200），供台幣 P&L 換算


def load_json(p: Path) -> dict:
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def read_trades() -> list[dict]:
    if not TRADES.exists():
        return []
    with open(TRADES, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_trades(trades: list[dict]):
    TRADES.parent.mkdir(parents=True, exist_ok=True)
    fields = ["entry_ts", "exit_ts", "dir", "entry_spread", "exit_spread",
              "entry_z", "exit_z", "pnl", "pnl_twd", "reason"]
    with open(TRADES, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for t in trades:
            w.writerow(t)


def write_summary(trades: list[dict]):
    SUMMARY.parent.mkdir(parents=True, exist_ok=True)
    pnls = [float(t["pnl"]) for t in trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p <= 0]
    cum = 0.0
    peak = 0.0
    max_dd = 0.0
    for p in pnls:
        cum += p
        peak = max(peak, cum)
        max_dd = min(max_dd, cum - peak)
    summary = {
        "asof": datetime.now().isoformat(timespec="seconds"),
        "trades": len(trades),
        "win_rate": round(len(wins) / len(pnls), 4) if pnls else None,
        "avg_win": round(sum(wins) / len(wins), 5) if wins else 0.0,
        "avg_loss": round(sum(losses) / len(losses), 5) if losses else 0.0,
        "cum_pnl": round(cum, 5),
        "cum_pnl_twd": round(cum * TXF_NOTIONAL, 0),
        "max_drawdown": round(max_dd, 5),
    }
    SUMMARY.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> int:
    pos = load_json(POS)
    st = load_json(STATE)
    cur_state = pos.get("state", "flat")
    prev_state = st.get("state", "flat")
    entry = pos.get("entry", {})

    trades = read_trades()
    open_trade = st.get("open_trade")

    # 轉折偵測
    if prev_state == "flat" and cur_state != "flat":
        # 進場
        open_trade = {
            "entry_ts": entry.get("ts", ""),
            "entry_spread": entry.get("spread"),
            "entry_z": entry.get("z"),
            "dir": cur_state,
        }
    elif prev_state != "flat" and cur_state == "flat":
        # 出場（平倉）
        if open_trade and open_trade.get("entry_spread") is not None and entry.get("spread") is not None:
            entry_spread = float(open_trade["entry_spread"])
            exit_spread = float(entry["spread"])
            pnl = (exit_spread - entry_spread) if open_trade["dir"] == "long" else (entry_spread - exit_spread)
            trades.append({
                "entry_ts": open_trade.get("entry_ts", ""),
                "exit_ts": entry.get("ts", ""),
                "dir": open_trade["dir"],
                "entry_spread": f"{entry_spread:.5f}",
                "exit_spread": f"{exit_spread:.5f}",
                "entry_z": f"{open_trade.get('entry_z')}",
                "exit_z": f"{entry.get('z')}",
                "pnl": f"{pnl:.5f}",
                "pnl_twd": f"{pnl * TXF_NOTIONAL:.0f}",
                "reason": entry.get("reason", ""),
            })
            open_trade = None

    # 每日快照（append）
    DAILY.parent.mkdir(parents=True, exist_ok=True)
    is_new = not DAILY.exists()
    with open(DAILY, "a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if is_new:
            w.writerow(["ts", "position", "spread", "entry_spread", "floating_pnl"])
        floating = None
        if cur_state != "flat" and open_trade and open_trade.get("entry_spread") is not None and entry.get("spread") is not None:
            s = float(entry["spread"]); es = float(open_trade["entry_spread"])
            floating = (s - es) if open_trade["dir"] == "long" else (es - s)
        w.writerow([datetime.now().isoformat(timespec="seconds"), cur_state,
                    entry.get("spread", ""), open_trade.get("entry_spread", "") if open_trade else "",
                    f"{floating:.5f}" if floating is not None else ""])

    # 寫回
    write_trades(trades)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({"state": cur_state, "open_trade": open_trade}, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = write_summary(trades)

    print(f"📊 Paper 狀態：{cur_state}｜完成 {summary['trades']} 筆｜勝率 {summary['win_rate']}｜累計 P&L {summary['cum_pnl']:+.4f}（{summary['cum_pnl_twd']:,.0f} 台幣）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
