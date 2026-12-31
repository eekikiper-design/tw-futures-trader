#!/usr/bin/env python3
"""手動平掉 PAPER 持倉（一次平完，用當前 signal 價；模擬 evaluate 的出場記錄）。

用法：
  cd <repo>  # 需在 repo 根執行（monitor_spread 用相對路徑）
  .venv\\Scripts\\python.exe scripts\\manual_close_paper.py
"""
import sys
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from monitor_spread import (  # noqa: E402
    load_position, save_position, paper_transition,
    append_trade, update_paper_summary,
)

SIGNAL = ROOT / "reports/sgx/spread_signal.json"
TXF_NOTIONAL = 9_000_000


def main() -> int:
    pos = load_position()
    if pos.get("state") == "flat":
        print("PAPER 已是空手，無需平倉")
        return 0
    entry = pos.get("entry") or {}
    sig = json.loads(SIGNAL.read_text(encoding="utf-8"))
    spread = sig.get("spread")
    z = sig.get("z")
    txf = sig.get("txf_mid")
    twn = sig.get("twn_price")
    ts = sig.get("ts", "")
    if None in (spread, z, txf, twn):
        print(f"signal 缺價：spread={spread} z={z} txf={txf} twn={twn}")
        return 1

    entry_sp = float(entry["spread"])
    pnl = entry_sp - spread  # 做空：entry − exit
    cur_vals = {"ts": ts, "spread": spread, "z": z, "txf": txf, "twn": twn}
    updated = {**pos, "state": "flat", "ts": ts, "entry": entry,
               "exit": cur_vals, "remaining": None, "rounds_done": 1}

    with paper_transition(pos, updated):
        append_trade(
            entry_ts=entry.get("ts", ""), exit_ts=ts, direction=pos["state"],
            entry_spread=entry_sp, exit_spread=spread,
            entry_z=entry.get("z"), exit_z=z,
            entry_txf=entry.get("txf"), entry_twn=entry.get("twn"),
            exit_txf=txf, exit_twn=twn,
            pnl=pnl, reason="manual_close",
        )
        update_paper_summary()
        save_position(updated)

    print(f"已手動平倉：{pos['state']} → flat")
    print(f"  entry_spread={entry_sp:.5f} → exit_spread={spread:.5f}")
    print(f"  pnl={pnl:+.5f}（約 NT${pnl * TXF_NOTIONAL:,.0f}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
