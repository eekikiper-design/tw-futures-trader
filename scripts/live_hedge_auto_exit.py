#!/usr/bin/env python3
"""實盤對沖自動出場（L1 確定性腳本）——使用者已授權（2026-12-28）。

規則：Z ≤ 2.0（出場）或 spread ≥ 1.6367（停損）→ 自動平倉：
  - 賣 2 TWN.2701（吃 bid，接受滑價）
  - 買 1 TXFA7（吃 ask，接受滑價）
觸發後寫 done 旗標，之後不再重複。異常（下單失敗）會發 Telegram 要求人工介入。
"""
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPF = ROOT.parent / "spf-twn"
SIGNAL = ROOT / "reports/sgx/spread_signal.json"
TWN_DEPTH = ROOT / "data/sgx/twn_depth.json"
DONE = ROOT / "reports/paper/live_hedge_exit_done.txt"
EXIT_Z = 2.5            # 出場：Z ≤ 2.5 平倉（2026-12-30 改：極端事件提前鎖利）
STOP_SPREAD = 1.6367
VENV = ROOT / ".venv" / "Scripts" / "python.exe"


def _load_env() -> dict:
    out = {}
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            out[k.strip()] = v.strip()
    return out


def send_telegram(text: str) -> None:
    env = _load_env()
    token, chat = env.get("TELEGRAM_BOT_TOKEN", ""), env.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat:
        return
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
    try:
        urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=10)
    except Exception:
        pass


def _twn_bid() -> float:
    bundle = json.loads(TWN_DEPTH.read_text(encoding="utf-8"))
    for c in bundle.get("contracts", []):
        if c.get("code") == "TWN.2701":
            d = c.get("depth") or {}
            bid = d.get("bid")
            return float(bid) if bid else 0.0
    return 0.0


def _close_foreign() -> bool:
    """賣 2 TWN.2701（close_twn.py：吃 bid、部分成交自動補單）。"""
    r = subprocess.run(
        [str(VENV), "close_twn.py"],
        cwd=str(SPF), capture_output=True, text=True, timeout=300,
    )
    out = r.stdout or ""
    print(out.strip())
    return "CLOSE_OK" in out


def _close_domestic() -> bool:
    r = subprocess.run(
        [str(VENV), "scripts/txf_buy_1.py"],
        cwd=str(ROOT), capture_output=True, text=True, timeout=180,
    )
    return "place_order done" in (r.stdout or "")


def main() -> int:
    if DONE.exists():
        return 0
    if not SIGNAL.exists():
        return 0
    sig = json.loads(SIGNAL.read_text(encoding="utf-8"))
    spread, z = sig.get("spread"), sig.get("z")
    if spread is None or z is None:
        return 0
    reason = None
    if spread >= STOP_SPREAD:
        reason = f"停損 spread={spread:.5f} ≥ {STOP_SPREAD}"
    elif z <= EXIT_Z:
        reason = f"出場 Z={z:.2f} ≤ {EXIT_Z}"
    if not reason:
        print(f"未觸發：spread={spread:.5f}（停損 {STOP_SPREAD}）｜Z={z:.2f}（出場 {EXIT_Z}）")
        return 0

    print(f"觸發：{reason} → 自動平倉")
    ok_foreign = _close_foreign()
    ok_domestic = _close_domestic()

    if ok_foreign and ok_domestic:
        DONE.parent.mkdir(parents=True, exist_ok=True)
        DONE.write_text(reason, encoding="utf-8")
        send_telegram(f"✅ 實盤對沖已自動平倉（{reason}）\n賣 2 TWN.2701＋買 1 TXFA7（吃盤面）")
        print("已平倉並寫入 done 旗標")
        return 0
    send_telegram(f"⚠️ 實盤對沖自動出場部分失敗（{reason}）：foreign={ok_foreign} domestic={ok_domestic}，請人工確認！")
    return 1


if __name__ == "__main__":
    sys.exit(main())
