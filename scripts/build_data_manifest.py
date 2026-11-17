#!/usr/bin/env python3
"""產生 data/manifest.json（只記 metadata，不複製資料）。"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATASETS = [
    ("bars", "data/bars", "Shioaji/CSV 1-min bars", "未授權再散布"),
    ("twse", "data/twse", "TWSE/T86 原始與正規化", "TWSE 條款"),
    ("asof_universe", "data/asof", "as-of universe / prices / leaders", "FinMind 非商業"),
    ("taifex_raw", "data/taifex/raw", "TAIFEX 官方期貨日資料", "TAIFEX 條款"),
    ("taifex_index", "data/taifex/index", "TX/TF/XIF/GTF/TMF 連續合約", "TAIFEX 條款"),
    ("taifex_continuous", "data/taifex/continuous", "股票期貨連續合約", "TAIFEX 條款"),
    ("taifex_liquidity", "data/taifex", "流動性面板 / mapping", "TAIFEX 條款"),
    ("finmind", "data/finmind", "FinMind 2023-2026", "FinMind 非商業"),
    ("finmind_2015_2022", "data/finmind_2015_2022", "FinMind 2015-2022", "FinMind 非商業"),
    ("market", "data/market", "衍生市場序列", "TAIFEX 條款"),
    ("catalog", "data/catalog", "資料目錄 metadata", "專案 metadata"),
    ("journal", "data/journal.sqlite", "交易/回測 SQLite", "專案私有"),
    ("margin", "data/margin", "TAIFEX 個股期貨保證金", "政府資料開放授權 1.0"),
    ("contract_adj", "data/contract_adj", "TAIFEX 股票期貨契約調整", "政府資料開放授權 1.0"),
    ("reference", "data/reference", "TAIFEX 結算價/部位限制/費率", "政府資料開放授權 1.0"),
]


def scan(path: Path) -> dict:
    if not path.exists():
        return {"exists": False, "files": 0, "size_bytes": 0, "last_modified": None}
    if path.is_file():
        st = path.stat()
        return {"exists": True, "files": 1, "size_bytes": st.st_size, "last_modified": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")}
    files = 0; size = 0; latest = 0.0
    for dirpath, _, names in os.walk(path):
        for name in names:
            p = Path(dirpath) / name
            try:
                st = p.stat(); files += 1; size += st.st_size; latest = max(latest, st.st_mtime)
            except OSError:
                pass
    return {"exists": True, "files": files, "size_bytes": size, "last_modified": datetime.fromtimestamp(latest).isoformat(timespec="seconds") if latest else None}


def main() -> int:
    rows = []
    for name, rel, source, license in DATASETS:
        rows.append({"id": name, "path": rel, "source": source, "license": license, "tracked": False, **scan(ROOT / rel)})
    out = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "project_version": "0.98.0",
        "note": "metadata only; large data not in git; use external backup or rebuild scripts",
        "datasets": rows,
    }
    path = ROOT / "data/manifest.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", path, "datasets", len(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
