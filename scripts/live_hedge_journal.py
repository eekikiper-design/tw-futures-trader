#!/usr/bin/env python3
"""實盤對沖的對帳帳本（live_hedge_journal.json）——記錄進場、出場、P&L、滑價、費用，
供「支持或優化策略可行性」回饋。

結構：
{
  "status": "open" | "closed",
  "entry": {ts, spread, z, legs: {TWN: {side,qty,price}, TXF: {side,qty,price}}, fx},
  "exit": {ts, spread, z, legs: {...}, pnl_twd, slippage_note, fee_note},
  "notes": [...]
}
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JOURNAL = ROOT / "reports" / "paper" / "live_hedge_journal.json"


def load() -> dict:
    if JOURNAL.exists():
        return json.loads(JOURNAL.read_text(encoding="utf-8"))
    return {}


def save(j: dict) -> None:
    JOURNAL.parent.mkdir(parents=True, exist_ok=True)
    JOURNAL.write_text(json.dumps(j, ensure_ascii=False, indent=2), encoding="utf-8")


def init_entry() -> dict:
    return {
        "status": "open",
        "strategy": "short_spread_txf_twn",
        "direction": "short spread（台指空＋富台多）",
        "entry": {
            "ts": "2026-12-28T16:4x",
            "spread_est": 1.6067,
            "z": 4.70,
            "fx": 33.045,
            "legs": {
                "TWN.2701": {"side": "B", "qty": 2, "price": 3164.0},
                "TXFA7": {"side": "S", "qty": 1, "price": 37828.0},
            },
        },
        "stop_spread": 1.6367,
        "exit_z": 2.0,
        "notes": ["首次實盤對沖（2026-12-28 夜盤）"],
    }


if __name__ == "__main__":
    save(init_entry())
    print("已初始化對帳帳本：", JOURNAL)
