"""資料目錄 metadata 索引。

第一版：OpenAPI endpoint 目錄 + 本地資料集；SQLite FTS5 搜尋。
只索引 metadata，不把原始資料塞進 index。
"""

from __future__ import annotations

import json
import re
import sqlite3
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

SWAGGER_URL = "https://openapi.twse.com.tw/v1/swagger.json"
OPENAPI_BASE = "https://openapi.twse.com.tw/v1"


@dataclass
class CatalogEntry:
    dataset_id: str
    name: str
    source: str
    endpoint: str = ""
    method: str = "GET"
    tags: List[str] = field(default_factory=list)
    summary: str = ""
    fields: List[Dict[str, str]] = field(default_factory=list)
    history_mode: str = "snapshot"  # snapshot / history / date-query / derived
    query_params: List[str] = field(default_factory=list)
    update_frequency: str = "unknown"
    coverage: str = ""
    license: str = "unknown"
    last_verified: str = ""
    local_path: str = ""
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def classify_history(path: str, summary: str) -> str:
    text = f"{path} {summary}".lower()
    if any(token in text for token in ("歷史", "history", "_hist", "frmsa", "tai50i", "mi_5mins_hist")):
        return "history"
    if any(token in text for token in ("t86", "三大法人")):
        return "date-query"
    if any(token in text for token in ("每日", "daily", "snapshot", "當日", "最新")):
        return "snapshot"
    return "snapshot"


def update_frequency(summary: str) -> str:
    if "每日" in summary or "daily" in summary.lower():
        return "daily"
    if "每月" in summary or "月" in summary:
        return "monthly"
    if "每季" in summary or "季" in summary:
        return "quarterly"
    if "每年" in summary or "年" in summary:
        return "yearly"
    return "unknown"


def build_entries_from_swagger(swagger: Dict[str, Any], today: Optional[date] = None) -> List[CatalogEntry]:
    entries: List[CatalogEntry] = []
    verified = (today or date.today()).isoformat()
    for path, methods in sorted((swagger.get("paths") or {}).items()):
        get = (methods or {}).get("get")
        if not get:
            continue
        summary = str(get.get("summary") or "")
        tags = [str(t) for t in get.get("tags") or []]
        fields = []
        try:
            schema = get["responses"]["200"]["schema"]
            props = schema.get("properties") or {}
            for name, prop in props.items():
                fields.append(
                    {
                        "name": str(name),
                        "type": str(prop.get("type") or ""),
                        "description": str(prop.get("description") or ""),
                    }
                )
        except (KeyError, TypeError):
            pass
        params = []
        for param in get.get("parameters") or []:
            if isinstance(param, dict) and param.get("name"):
                params.append(str(param["name"]))
        entries.append(
            CatalogEntry(
                dataset_id=path.strip("/").replace("/", "."),
                name=summary or path,
                source="TWSE OpenAPI",
                endpoint=f"{OPENAPI_BASE}{path}",
                tags=tags,
                summary=summary,
                fields=fields,
                history_mode=classify_history(path, summary),
                query_params=params,
                update_frequency=update_frequency(summary),
                coverage="latest available / verify",
                license="TWSE OpenAPI terms; verify before redistribution",
                last_verified=verified,
                notes="OpenAPI 多為最新快照，不代表可查歷史。",
            )
        )
    return entries


def local_entries(today: Optional[date] = None) -> List[CatalogEntry]:
    verified = (today or date.today()).isoformat()
    return [
        CatalogEntry(
            dataset_id="local.bars",
            name="本地 1 分 K bars",
            source="local",
            local_path="data/bars",
            history_mode="history",
            update_frequency="daily",
            coverage="33 symbols; 5 sectors 2023-2026 full; 3 sectors 2025+",
            last_verified=verified,
            notes="CSV: ts, open, high, low, close, volume；日盤 08:45-13:45。",
        ),
        CatalogEntry(
            dataset_id="twse.t86",
            name="TWSE T86 三大法人逐檔買賣超",
            source="TWSE rwd",
            endpoint="https://www.twse.com.tw/rwd/zh/fund/T86?date=YYYYMMDD&selectType=ALL&response=json",
            history_mode="date-query",
            query_params=["date", "selectType", "response"],
            update_frequency="daily",
            coverage="124/930 trading days (2026-11-15 audit)",
            last_verified=verified,
            local_path="data/twse/history/t86",
            notes="可指定日期；歷史批次受 WAF 限流。欄位為股數，net_value 用本地收盤價近似。",
        ),
        CatalogEntry(
            dataset_id="twse.sector_flows",
            name="板塊法人流聚合",
            source="derived",
            history_mode="derived",
            update_frequency="daily",
            coverage="124 days x 8 sectors",
            last_verified=verified,
            local_path="data/twse/history/sector_flows.csv",
            notes="由 T86 + 板塊名單 + 收盤價聚合；net_value 為近似值。",
        ),
        CatalogEntry(
            dataset_id="local.intel_packet",
            name="每日 intel 決策包",
            source="local/derived",
            history_mode="derived",
            update_frequency="daily",
            coverage="per generated date",
            last_verified=verified,
            local_path="data/intel",
            notes="schema_version=1；news_available 目前 false；不直接下單。",
        ),
        CatalogEntry(
            dataset_id="finmind.prices",
            name="FinMind 日線價格",
            source="FinMind",
            endpoint="https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockPrice",
            history_mode="date-query",
            query_params=["data_id", "start_date", "end_date"],
            update_frequency="daily",
            coverage="33 symbols x 932 trading days (2023-01-03~2026-11-13)",
            license="FinMind Free/Backer/Sponsor: non-commercial; Sponsor Pro: commercial",
            last_verified=verified,
            local_path="data/finmind/prices",
            notes="open/high/low/close/volume；可補 bars 缺漏，支援 next-open 回測。",
        ),
        CatalogEntry(
            dataset_id="finmind.institutional",
            name="FinMind 三大法人歷史",
            source="FinMind",
            endpoint="https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockInstitutionalInvestorsBuySell",
            history_mode="date-query",
            query_params=["data_id", "start_date", "end_date"],
            update_frequency="daily",
            coverage="33 symbols x 932 trading days (2023-01-03~2026-11-13)",
            license="FinMind Free/Backer/Sponsor: non-commercial; Sponsor Pro: commercial",
            last_verified=verified,
            local_path="data/finmind",
            notes="與 TWSE T86 124 天 overlap 4 欄完全相等；需 FINMIND_TOKEN。",
        ),
        CatalogEntry(
            dataset_id="twse.holiday_schedule",
            name="TWSE 官方交易日曆（開休市）",
            source="TWSE OpenAPI",
            endpoint="https://openapi.twse.com.tw/v1/holidaySchedule/holidaySchedule",
            history_mode="snapshot",
            update_frequency="yearly",
            coverage="目前回傳 2027（民國116年）；不含 2023-2026",
            last_verified=verified,
            notes="可用於未來交易日曆；不能校正 2023-2026 T86 缺漏。",
        ),
        CatalogEntry(
            dataset_id="local.sectors",
            name="板塊/龍頭名單",
            source="local/config",
            history_mode="static",
            update_frequency="manual",
            coverage="8 sectors / 33 symbols",
            last_verified=verified,
            local_path="config/sectors.yaml",
            notes="twse_index 對應官方類股指數名稱。",
        ),
    ]


class DataCatalog:
    def __init__(self, root: str | Path = "data/catalog"):
        self.root = Path(root)
        self.jsonl_path = self.root / "catalog.jsonl"
        self.db_path = self.root / "catalog.db"

    def write(self, entries: Iterable[CatalogEntry]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        entries = list(entries)
        with self.jsonl_path.open("w", encoding="utf-8") as fh:
            for entry in entries:
                fh.write(json.dumps(entry.to_dict(), ensure_ascii=False) + "\n")
        self._rebuild_sqlite(entries)

    def _rebuild_sqlite(self, entries: List[CatalogEntry]) -> None:
        if self.db_path.exists():
            self.db_path.unlink()
        conn = sqlite3.connect(self.db_path)
        try:
            try:
                conn.execute(
                    "CREATE VIRTUAL TABLE entries USING fts5("
                    "dataset_id UNINDEXED, name, summary, tags, fields, content)"
                )
                fts = True
            except sqlite3.OperationalError:
                conn.execute(
                    "CREATE TABLE entries (dataset_id TEXT PRIMARY KEY, name TEXT, "
                    "summary TEXT, tags TEXT, fields TEXT, content TEXT)"
                )
                fts = False
            for entry in entries:
                data = entry.to_dict()
                content = " ".join(
                    [entry.dataset_id, entry.name, entry.summary, " ".join(entry.tags)]
                    + [f["name"] + " " + f["description"] for f in entry.fields]
                    + [entry.local_path]
                )
                conn.execute(
                    "INSERT INTO entries VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        entry.dataset_id,
                        entry.name,
                        entry.summary,
                        " ".join(entry.tags),
                        json.dumps(entry.fields, ensure_ascii=False),
                        content,
                    ),
                )
            conn.commit()
            self._fts = fts
        finally:
            conn.close()

    def search(self, query: str, limit: int = 20) -> List[Dict[str, Any]]:
        if not self.db_path.exists():
            return self._search_jsonl(query, limit)
        conn = sqlite3.connect(self.db_path)
        try:
            rows = []
            try:
                rows = conn.execute(
                    "SELECT dataset_id, name, summary, tags FROM entries "
                    "WHERE entries MATCH ? LIMIT ?",
                    (query, limit),
                ).fetchall()
            except sqlite3.OperationalError:
                rows = []
            if not rows:
                # FTS 對中文斷詞常失效；退回 substring 搜尋
                like = f"%{query}%"
                rows = conn.execute(
                    "SELECT dataset_id, name, summary, tags FROM entries "
                    "WHERE name LIKE ? OR summary LIKE ? OR tags LIKE ? OR content LIKE ? LIMIT ?",
                    (like, like, like, like, limit),
                ).fetchall()
            return [
                {"dataset_id": r[0], "name": r[1], "summary": r[2], "tags": r[3]}
                for r in rows
            ]
        finally:
            conn.close()

    def _search_jsonl(self, query: str, limit: int) -> List[Dict[str, Any]]:
        if not self.jsonl_path.exists():
            return []
        q = query.lower()
        results = []
        for line in self.jsonl_path.read_text(encoding="utf-8").splitlines():
            entry = json.loads(line)
            text = json.dumps(entry, ensure_ascii=False).lower()
            if q in text:
                results.append(
                    {
                        "dataset_id": entry["dataset_id"],
                        "name": entry["name"],
                        "summary": entry["summary"],
                        "tags": entry["tags"],
                    }
                )
        return results[:limit]

    def show(self, dataset_id: str) -> Optional[Dict[str, Any]]:
        if not self.jsonl_path.exists():
            return None
        for line in self.jsonl_path.read_text(encoding="utf-8").splitlines():
            entry = json.loads(line)
            if entry["dataset_id"] == dataset_id or entry["dataset_id"].endswith(dataset_id):
                return entry
        return None
