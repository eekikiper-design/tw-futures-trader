#!/usr/bin/env python3
"""抓 as-of 龍頭們的歷史三大法人。"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from tw_futures.intel.finmind import FinMindClient


def main() -> int:
    token_path = Path(__file__).resolve().parents[1] / ".env"
    try:
        from dotenv import load_dotenv
        load_dotenv(token_path)
    except ImportError:
        pass
    leaders = pd.read_csv("data/asof/asof_leaders.csv", dtype={"symbol": str})
    symbols = sorted(leaders.symbol.unique())
    out = Path("data/asof/institutional")
    out.mkdir(parents=True, exist_ok=True)
    client = FinMindClient()
    usage = client.usage()
    print("usage", usage.user_count, usage.api_request_limit)
    for idx, symbol in enumerate(symbols, 1):
        path = out / f"{symbol}.csv"
        if path.exists():
            continue
        rows = client.fetch_institutional(symbol, date(2015, 1, 5), date(2022, 12, 30))
        pd.DataFrame([
            {
                "date": r.date.isoformat(),
                "symbol": r.symbol,
                "foreign_net_shares": r.foreign_net_shares,
                "trust_net_shares": r.trust_net_shares,
                "dealer_net_shares": r.dealer_net_shares,
                "total_net_shares": r.total_net_shares,
            }
            for r in rows
        ]).to_csv(path, index=False, encoding="utf-8")
        print(f"{idx}/{len(symbols)} {symbol} {len(rows)}")
    usage = client.usage()
    print("usage after", usage.user_count, usage.api_request_limit)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
