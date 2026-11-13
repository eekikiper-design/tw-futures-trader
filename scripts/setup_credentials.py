#!/usr/bin/env python3
"""安全寫入 Shioaji 憑證到 .env。

特色：
- 使用 getpass：輸入不會顯示、不會進 shell history
- 只寫入本機 .env，權限 600
- 不印出 Key / Secret
- 不包含交易或 CA（等你開期貨戶/正式環境再補）

用法：
    cd tw-futures-trader
    python scripts/setup_credentials.py
"""

from __future__ import annotations

import getpass
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = PROJECT_ROOT / ".env"


def _ask(prompt: str) -> str:
    try:
        return getpass.getpass(prompt)
    except (EOFError, KeyboardInterrupt):
        print("\n已取消")
        sys.exit(1)
    except Exception:
        # 某些 IDE / 非 TTY 環境沒有 getpass，退回一般輸入
        return input(prompt)


def main() -> int:
    print("設定 Shioaji 憑證（輸入不會顯示）")
    print("請到 API 管理頁，用複製按鈕取得 API Key / Secret Key。")
    print("注意：API Key 與 Secret Key 不要互換。\n")

    api_key = _ask("SJ_API_KEY: ").strip()
    secret_key = _ask("SJ_SEC_KEY: ").strip()

    if not api_key or not secret_key:
        print("有欄位是空的，取消。")
        return 1
    if any(ch.isspace() for ch in api_key + secret_key):
        print("偵測到空白字元，請重新複製（不要手打）。取消。")
        return 1

    content = (
        "# 由 scripts/setup_credentials.py 產生\n"
        f"SJ_API_KEY={api_key}\n"
        f"SJ_SEC_KEY={secret_key}\n"
        "\n"
        "# 尚未開期貨戶／正式環境，CA 先留空\n"
        "SJ_CA_PATH=\n"
        "SJ_CA_PASSWD=\n"
        "\n"
        "# 實盤總開關（先關閉）\n"
        "ENABLE_LIVE_TRADING=false\n"
    )

    if ENV_PATH.exists():
        backup = ENV_PATH.with_name(".env.bak")
        try:
            backup.write_text(ENV_PATH.read_text(encoding="utf-8"), encoding="utf-8")
            os.chmod(backup, 0o600)
        except OSError:
            pass

    ENV_PATH.write_text(content, encoding="utf-8")
    os.chmod(ENV_PATH, 0o600)
    print(f"\n已寫入 {ENV_PATH}（權限 600）")
    print("下一步：python -m tw_futures probe --mode simulation")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
