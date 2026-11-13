"""敏感資訊處理工具。"""

from __future__ import annotations

from typing import Any


def redact_secrets(text: Any, *secrets: str) -> str:
    """把文字中的 API Key / Secret 換成 ***。"""
    result = str(text)
    for secret in secrets:
        if secret and len(secret) >= 8:
            result = result.replace(secret, "***")
    return result


def redact_object(value: Any, *secrets: str) -> Any:
    """遞迴redact dict/list 中的字串（給 probe 報告用）。"""
    if isinstance(value, str):
        return redact_secrets(value, *secrets)
    if isinstance(value, dict):
        return {key: redact_object(item, *secrets) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_object(item, *secrets) for item in value]
    return value
