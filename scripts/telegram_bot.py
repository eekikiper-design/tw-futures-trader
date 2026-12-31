#!/usr/bin/env python3
"""雙向 Telegram 橋接 Bot（長輪詢）。

流程：
  你 → Telegram → 寫入 data/telegram/inbox.jsonl
  agent（排程觸發）→ 讀 inbox → 回應寫入 data/telegram/outbox.jsonl
  本 Bot → 讀 outbox → sendMessage 回給你

用法：python scripts/telegram_bot.py（需長期執行，可用 launchd 或獨立 terminal）
"""

from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(".env")
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
DIR = Path("data/telegram")
INBOX = DIR / "inbox.jsonl"
OUTBOX = DIR / "outbox.jsonl"
KILL_PATH = Path("KILL_SWITCH")


def api(method: str, **params):
    url = f"https://api.telegram.org/bot{TOKEN}/{method}"
    data = urllib.parse.urlencode(params).encode()
    with urllib.request.urlopen(url, data=data, timeout=10) as r:
        return json.load(r)


def send(text: str):
    try:
        api("sendMessage", chat_id=CHAT_ID, text=text, disable_web_page_preview="true")
    except Exception as e:  # pragma: no cover
        print(f"send error: {e}")


def append_jsonl(path: Path, obj: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def read_jsonl(path: Path):
    if not path.exists():
        return []
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return rows


def main() -> int:
    if not TOKEN or not CHAT_ID:
        print("未設定 TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID")
        return 1
    offset = 0
    send("✅ 雙向 Telegram 橋接已上線。傳訊息即可（agent 每 10 分鐘回覆一次）")
    print(f"Bot 啟動，inbox={INBOX} outbox={OUTBOX}")
    while True:
        # 1) 收訊息 → inbox
        try:
            updates = api("getUpdates", offset=offset, timeout=30)
            for u in updates.get("result", []):
                offset = u["update_id"] + 1
                msg = u.get("message") or u.get("edited_message")
                if not msg:
                    continue
                text = msg.get("text", "")
                chat = msg["chat"]["id"]
                if not text:
                    continue
                append_jsonl(INBOX, {
                    "id": msg["message_id"], "chat_id": chat, "text": text,
                    "ts": datetime.now().isoformat(), "processed": False,
                })
                # 緊急中止：立即建 KILL_SWITCH（秒級，不等排程處理）
                if any(w in text.lower() for w in ("kill", "stop", "停止", "平倉", "中止", "紧急", "緊急")):
                    KILL_PATH.write_text(f"telegram: {text}", encoding="utf-8")
                    send("🛑 已建 KILL_SWITCH，L1 引擎將「只平倉、不開新倉」並停機")
                else:
                    send("✅ 已收到，處理中…")
        except Exception as e:
            print(f"getUpdates error: {e}")
        # 2) 發回應（outbox 未送出的）→ Telegram
        rows = read_jsonl(OUTBOX)
        new_rows = []
        for r in rows:
            if not r.get("sent", False):
                try:
                    send(r["text"])
                    r["sent"] = True
                    r["sent_ts"] = datetime.now().isoformat()
                except Exception as e:
                    print(f"send outbox error: {e}")
            new_rows.append(r)
        with open(OUTBOX, "w", encoding="utf-8") as f:
            for r in new_rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        time.sleep(2)


if __name__ == "__main__":
    raise SystemExit(main())
