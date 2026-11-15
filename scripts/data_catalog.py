#!/usr/bin/env python3
"""建立/查詢資料目錄 metadata 索引。"""

from __future__ import annotations

import argparse
import json
import urllib.request
from pathlib import Path

from tw_futures.intel.catalog import (
    DataCatalog,
    build_entries_from_swagger,
    local_entries,
)


def fetch_swagger(url: str) -> dict:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 tw-futures-trader/0.38",
            "Accept": "application/json,*/*",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_build = sub.add_parser("build")
    p_build.add_argument("--swagger", default="https://openapi.twse.com.tw/v1/swagger.json")
    p_build.add_argument("--out", default="data/catalog")

    p_search = sub.add_parser("search")
    p_search.add_argument("query")
    p_search.add_argument("--limit", type=int, default=20)
    p_search.add_argument("--root", default="data/catalog")

    p_examples = sub.add_parser("examples")
    p_examples.add_argument("--root", default="data/catalog")

    p_show = sub.add_parser("show")
    p_show.add_argument("dataset_id")
    p_show.add_argument("--root", default="data/catalog")

    args = parser.parse_args()
    if args.cmd == "build":
        swagger = fetch_swagger(args.swagger)
        entries = build_entries_from_swagger(swagger) + local_entries()
        catalog = DataCatalog(args.out)
        catalog.write(entries)
        print(f"indexed {len(entries)} entries -> {args.out}")
        return 0
    if args.cmd == "search":
        catalog = DataCatalog(args.root)
        for row in catalog.search(args.query, args.limit):
            print(f"{row['dataset_id']}\t{row['name']}\t{row['tags']}")
        return 0
    if args.cmd == "examples":
        catalog = DataCatalog(args.root)
        examples = [
            ("外資", "哪個 endpoint 有外資資料？"),
            ("歷史", "哪些資料集可查歷史？"),
            ("t86", "T86 本地覆蓋與限制"),
            ("指數", "類股/大盤指數"),
            ("交易日曆", "開休市"),
        ]
        for query, purpose in examples:
            print(f"\n# {query} — {purpose}")
            for row in catalog.search(query, 5):
                print(f"  {row['dataset_id']}\t{row['name']}")
        return 0
    if args.cmd == "show":
        catalog = DataCatalog(args.root)
        entry = catalog.show(args.dataset_id)
        if entry is None:
            print("not found")
            return 1
        print(json.dumps(entry, ensure_ascii=False, indent=2))
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
