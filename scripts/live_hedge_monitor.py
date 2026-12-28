#!/usr/bin/env python3
"""實盤對沖監控：盯 spread（停損）＋ Z（出場），觸發即 Telegram 通知。

用法：
  .venv\\Scripts\\python.exe scripts\\live_hedge_monitor.py
"""
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIGNAL = ROOT / "reports/sgx/spread_signal.json"
ENTRY_SPREAD = 1.6067   # 進場 spread（2026-12-28 實盤對沖）
STOP_SPREAD = 1.6367    # 停損：−3% 價差（short spread，價差漲到此就認賠）
EXIT_Z = 2.0            # 出場：Z 收斂到 2 平倉


def _load_env() -> dict:
    out = {}
    p = ROOT / ".env"
    if not p.exists():
        return out
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        out[k.strip()] = v.strip()
    return out


def send_telegram(text: str) -> bool:
    env = _load_env()
    token = env.get("TELEGRAM_BOT_TOKEN", "")
    chat = env.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat:
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
    try:
        urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=10)
        return True
    except Exception:
        return False


def main() -> int:
    if not SIGNAL.exists():
        return 0
    sig = json.loads(SIGNAL.read_text(encoding="utf-8"))
    spread = sig.get("spread")
    z = sig.get("z")
    if spread is None or z is None:
        return 0
    msgs = []
    if spread >= STOP_SPREAD:
        msgs.append(f"🔴 實盤對沖【停損】spread={spread:.5f} ≥ {STOP_SPREAD}（進場 {ENTRY_SPREAD}）→ 平倉認賠")
    elif z is not None and z <= EXIT_Z:
        msgs.append(f"🟢 實盤對沖【出場】Z={z:.2f} ≤ {EXIT_Z} → 平倉獲利")
    else:
        # 未觸發，只印監控狀態（不發 Telegram 避免洗版）
        print(f"監控：spread={spread:.5f}（停損 {STOP_SPREAD}）｜Z={z:.2f}（出場 {EXIT_Z}）")
        return 0
    for m in msgs:
        print(m)
        send_telegram(m)
    return 0


if __name__ == "__main__":
    sys.exit(main())
