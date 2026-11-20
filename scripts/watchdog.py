#!/usr/bin/env python3
"""獨立 Watchdog：監測交易進程的 status.json 心跳，停滯即發 Telegram 通知。

與交易主程式「分開的進程」（用 launchd 常駐）。交易進程每 30 秒寫一次
data/status.json（含 ts 時間戳 + running 狀態），Watchdog 每 30 秒檢查：
- 心跳停滯 > STALE_SEC 秒 → 交易進程掛掉/斷線 → 發 Telegram 警示
- 只警示一次，恢復後自動重設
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
STATUS = Path("data/status.json")
STALE_SEC = 120       # 心跳停滯 120 秒 = 交易進程掛掉
CHECK_INTERVAL = 30   # 每 30 秒檢查一次


def send(text: str) -> None:
    if not TOKEN or not CHAT_ID:
        return
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": CHAT_ID, "text": text, "disable_web_page_preview": "true"}).encode()
    try:
        urllib.request.urlopen(url, data=data, timeout=10)
    except Exception as e:  # pragma: no cover
        print(f"alert send error: {e}")


def main() -> int:
    alerted = False
    print(f"Watchdog 啟動，監測 {STATUS}（停滯門檻 {STALE_SEC} 秒）")
    while True:
        problem = None
        if not STATUS.exists():
            problem = "交易進程未啟動（status.json 不存在）"
        else:
            try:
                payload = json.loads(STATUS.read_text(encoding="utf-8"))
                ts = datetime.fromisoformat(payload["ts"])
                age = (datetime.now(ts.tzinfo) - ts).total_seconds()
                running = payload.get("running", True)
                if not running:
                    problem = f"交易進程已停止（running=False，最後事件：{payload.get('last_event')}）"
                elif age > STALE_SEC:
                    problem = f"交易進程心跳停滯 {age:.0f} 秒，可能已掛掉，請人工檢查/平倉"
            except Exception as e:  # pragma: no cover
                problem = f"讀取 status.json 失敗：{e}"

        if problem and not alerted:
            send(f"🚨 {problem}")
            print(f"警示：{problem}")
            alerted = True
        elif not problem and alerted:
            print("交易進程已恢復，重設警示")
            alerted = False
        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    raise SystemExit(main())
