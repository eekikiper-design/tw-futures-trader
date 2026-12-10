#!/usr/bin/env python3
"""測試：Shioaji 抓 TXF/MTX 1分K 歷史（先驗證權限與可用性）。"""

from __future__ import annotations

import os

import pandas as pd
from dotenv import load_dotenv

load_dotenv(".env")


def main() -> int:
    import shioaji as sj

    api = sj.Shioaji()
    key = os.environ.get("SJ_API_KEY", "").strip()
    sec = os.environ.get("SJ_SEC_KEY", "").strip()
    if not key or not sec:
        print("缺少 SJ_API_KEY / SJ_SEC_KEY")
        return 1
    accounts = api.login(api_key=key, secret_key=sec, force_refresh=True)
    print("login ok, accounts:", [(a.account_type, a.account_id) for a in accounts])
    for code in ("TXF", "MTX"):
        c = api.contracts.get(code)
        if c is None:
            print(f"{code}: contract not found")
            continue
        try:
            kb = api.kbars(contract=c, start="2026-11-10", end="2026-11-11")
            ts = pd.to_datetime(kb.ts)
            print(f"{code}: {len(ts)} bars, range {ts.min()} .. {ts.max()}, sample close {kb.Close[-1] if len(kb.Close) else None}")
        except Exception as e:
            print(f"{code}: kbars error -> {type(e).__name__}: {e}")
    api.logout()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
