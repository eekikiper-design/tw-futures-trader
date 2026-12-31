#!/usr/bin/env python3
"""處理 Telegram inbox 的使用者指令（緊急中止、狀態查詢、回覆）。

由排程定期觸發（建議每 5 分鐘），讀 `data/telegram/inbox.jsonl` 未處理訊息，
執行指令後回覆寫入 `data/telegram/outbox.jsonl`（telegram_bot.py 會送出）。

支援指令（不分大小寫）：
  kill / 停止 / 平倉 / 中止 / stop   → 在 repo 根建 KILL_SWITCH（L1 引擎偵測→只平倉不開新倉→停機）
  狀態 / status / 查詢 / 持倉        → 回覆 signal 的 Z / 持倉 / 保證金摘要
  幫助 / help / 指令                → 回覆可用指令清單

用法：
  .venv\\Scripts\\python.exe scripts\\handle_telegram_inbox.py
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INBOX = ROOT / "data" / "telegram" / "inbox.jsonl"
OUTBOX = ROOT / "data" / "telegram" / "outbox.jsonl"
KILL_SWITCH = ROOT / "KILL_SWITCH"
SIGNAL = ROOT / "reports" / "sgx" / "spread_signal.json"
POSITION = ROOT / "data" / "sgx" / "position.json"
MARGIN = ROOT / "reports" / "paper" / "margin_status.txt"

KILL_WORDS = {"kill", "stop", "停止", "平倉", "中止", "停", "紧急", "緊急"}
STATUS_WORDS = {"status", "狀態", "查詢", "持倉", "状态", "z", "spread"}
HELP_WORDS = {"help", "幫助", "指令", "说明", "說明", "?", "菜單", "菜单", "menu"}
MARGIN_WORDS = {"margin", "權益", "权益", "保證金", "保证金", "資金", "资金"}
SYSTEM_WORDS = {"系統", "系统", "連線", "连线", "心跳", "heartbeat", "engine"}


def _read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return rows


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                    encoding="utf-8")


def _append_outbox(text: str) -> None:
    OUTBOX.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTBOX, "a", encoding="utf-8") as f:
        f.write(json.dumps({"text": text, "ts": datetime.now().isoformat(),
                            "sent": False}, ensure_ascii=False) + "\n")


def _status_text() -> str:
    try:
        sig = json.loads(SIGNAL.read_text(encoding="utf-8"))
    except Exception:
        return "⚠️ 讀不到 signal.json（監控未運行？）"
    z = sig.get("z")
    txf = sig.get("txf_mid")
    twn = sig.get("twn_price")
    fx = sig.get("usdtwd")
    pos = "?"
    try:
        pos = json.loads(POSITION.read_text(encoding="utf-8")).get("state", "?")
    except Exception:
        pass
    lines = ["📊 即時狀態", f"Z={z if z is not None else '—'}", f"TXF={txf if txf is not None else '—'}"]
    if twn is not None and fx is not None:
        lines.append(f"TWN={twn} FX={fx}")
    lines.append(f"PAPER 持倉={pos}")
    return "\n".join(lines)


def _margin_text() -> str:
    try:
        m = json.loads(MARGIN.read_text(encoding="utf-8"))
    except Exception:
        return "⚠️ 讀不到保證金狀態（margin_check 未運行？）"
    return f"💰 帳戶保證金狀態\n狀態：{m.get('status', '—')}\n日期：{m.get('daily', '—')}"


def _system_text() -> str:
    try:
        sig = json.loads(SIGNAL.read_text(encoding="utf-8"))
    except Exception:
        return "⚠️ 讀不到 signal.json（監控未運行？）"
    chk = sig.get("execution_check", {})
    reason = chk.get("reason", "")
    line = (f"🤖 系統與連線\n"
            f"心跳：{sig.get('heartbeat', '—')}\n"
            f"模式：{chk.get('mode', '—')}\n"
            f"執行狀態：{chk.get('status', '—')}")
    if reason:
        line += f"（{reason}）"
    return line


def _menu_text() -> str:
    return ("📋 使用菜單（輸入關鍵字查詢對應資訊）：\n"
            "  狀態 / 查詢 / 持倉     → 即時 Z、價差、持倉\n"
            "  權益 / 保證金          → 帳戶權益與保證金\n"
            "  系統 / 連線 / 心跳     → 監控心跳與連線狀態\n"
            "  KILL / 停止 / 平倉     → 緊急中止（只平倉不開新倉）\n"
            "  幫助 / 菜單 / ?        → 顯示本菜單")


def main() -> int:
    rows = _read_jsonl(INBOX)
    outbox_dirty = False
    processed_any = False
    new_rows = []
    for r in rows:
        if r.get("processed"):
            new_rows.append(r)
            continue
        text = (r.get("text") or "").strip().lower()
        reply = None
        if any(w in text for w in KILL_WORDS):
            KILL_SWITCH.write_text(f"telegram kill: {r.get('text', '')}", encoding="utf-8")
            reply = ("🛑 已建 KILL_SWITCH。L1 引擎偵測到會「只平倉、不開新倉」並停機。"
                     "\n（若要解除：刪除 repo 根 KILL_SWITCH 檔案）")
        elif any(w in text for w in STATUS_WORDS):
            reply = _status_text()
        elif any(w in text for w in MARGIN_WORDS):
            reply = _margin_text()
        elif any(w in text for w in SYSTEM_WORDS):
            reply = _system_text()
        elif any(w in text for w in HELP_WORDS) or text == "":
            reply = _menu_text()
        else:
            reply = f"❓ 無法辨識「{r.get('text')}」，請用下列關鍵字：\n\n" + _menu_text()
        if reply is not None:
            _append_outbox(reply)
            outbox_dirty = True
        r["processed"] = True
        r["processed_ts"] = datetime.now().isoformat()
        processed_any = True
        new_rows.append(r)
    # 修正：原 `if new_rows != rows` 因 dict 原地修改永遠為 False，導致 processed 從不寫回、
    # 每 5 分鐘重複處理同一批訊息。改以 processed_any 判斷是否需寫回。
    if processed_any:
        _write_jsonl(INBOX, new_rows)
    if outbox_dirty:
        print("已處理新指令並寫入 outbox")
    else:
        print("無新指令")
    return 0


if __name__ == "__main__":
    sys.exit(main())
