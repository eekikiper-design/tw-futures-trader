#!/usr/bin/env python3
"""價差監控 watchdog：檢查 monitor 心跳是否正常，異常時 Telegram 告警。

讀 reports/sgx/spread_signal.json 的 heartbeat（監控每分鐘更新一次）。
夜盤時段（15:00~05:00）若心跳超過 5 分鐘沒更新 → 監控可能掛了 → 告警。

用法：python scripts/watchdog_spread.py
"""

from __future__ import annotations

import json
import os
from datetime import datetime, time
from pathlib import Path

from dotenv import load_dotenv

SIGNAL = Path("reports/sgx/spread_signal.json")
STALE_MIN = 5  # 心跳超過 5 分鐘視為 stale


def is_night(now: datetime) -> bool:
    t = now.time()
    return t >= time(15, 0) or t <= time(5, 0)


def send_telegram(text: str) -> bool:
    load_dotenv(".env")
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        return False
    import urllib.parse
    import urllib.request
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode()
    with urllib.request.urlopen(url, data=data, timeout=10):
        return True


def main() -> int:
    now = datetime.now()
    # 休市（非夜盤）時段不告警
    if not is_night(now):
        print(f"{now:%H:%M} 非夜盤時段，跳過")
        return 0

    if not SIGNAL.exists():
        msg = "⚠️ 價差監控 watchdog：找不到 signal.json，監控可能未啟動"
        print(msg)
        send_telegram(msg)
        return 1

    try:
        sig = json.loads(SIGNAL.read_text(encoding="utf-8"))
        hb = sig.get("heartbeat", "")
        hb_dt = datetime.fromisoformat(hb)
        age = (now - hb_dt).total_seconds() / 60
    except Exception:
        print("signal.json 解析失敗")
        return 1

    if age > STALE_MIN:
        msg = (f"⚠️ 價差監控心跳停滯 {age:.0f} 分鐘（> {STALE_MIN}）\n"
               f"最後心跳 {hb}，監控可能掛了，請檢查")
        print(msg)
        send_telegram(msg)
        return 1
    else:
        print(f"✅ 監控正常，心跳 {age:.0f} 分鐘前（{hb}），Z={sig.get('z')} 倉位={sig.get('position')}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
