"""通知：console + Telegram（可選）。

不需要額外套件；Telegram 用標準庫 urllib 呼叫 Bot API。
設定環境變數：
    TELEGRAM_BOT_TOKEN=...
    TELEGRAM_CHAT_ID=...
"""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from typing import Optional

from .logger import get_logger

log = get_logger("notify")


class Notifier:
    def __init__(
        self,
        bot_token: Optional[str] = None,
        chat_id: Optional[str] = None,
        enabled: bool = True,
    ):
        self.bot_token = bot_token or os.environ.get("TELEGRAM_BOT_TOKEN", "")
        self.chat_id = chat_id or os.environ.get("TELEGRAM_CHAT_ID", "")
        self.enabled = enabled and bool(self.bot_token and self.chat_id)

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.enabled and self.bot_token and self.chat_id)

    def _send(self, text: str) -> None:
        if not self.telegram_enabled:
            return
        data = urllib.parse.urlencode(
            {"chat_id": self.chat_id, "text": text, "disable_web_page_preview": "true"}
        ).encode()
        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        try:
            with urllib.request.urlopen(url, data=data, timeout=5) as resp:  # noqa: S310
                resp.read()
        except Exception as exc:  # pragma: no cover - 網路錯誤不影響交易
            log.warning("Telegram 通知失敗：%s", exc)

    def info(self, message: str) -> None:
        log.info(message)
        self._send(f"ℹ️ {message}")

    def warn(self, message: str) -> None:
        log.warning(message)
        self._send(f"⚠️ {message}")

    def error(self, message: str) -> None:
        log.error(message)
        self._send(f"🛑 {message}")

    def trade(self, message: str) -> None:
        log.info(message)
        self._send(f"📈 {message}")
