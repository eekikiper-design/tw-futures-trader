#!/usr/bin/env python3
"""agent 回覆寫入 outbox.jsonl（供排程任務/agent 呼叫）。

用法：
  python scripts/telegram_reply.py --text "回覆內容"
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

OUTBOX = Path("data/telegram/outbox.jsonl")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", required=True, help="回覆文字")
    args = ap.parse_args()
    OUTBOX.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTBOX, "a", encoding="utf-8") as f:
        f.write(json.dumps({
            "text": args.text, "ts": datetime.now().isoformat(), "sent": False,
        }, ensure_ascii=False) + "\n")
    print(f"已寫入 outbox：{args.text[:40]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
