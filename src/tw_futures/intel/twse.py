"""TWSE 官方資料 adapter：類股指數 + 三大法人。

端點：
- MI_INDEX?date=YYYYMMDD&type=IND&response=json
- T86?date=YYYYMMDD&selectType=ALL&response=json

只抓公開資料；不送單。欄位以官方 fields 名稱為準，不用固定 index。
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

from ..constants import TAIPEI
from ..research import SectorConfig

SECTOR_INDEX_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"
INSTITUTIONAL_URL = "https://www.twse.com.tw/rwd/zh/fund/T86"
HOLIDAY_URL = "https://openapi.twse.com.tw/v1/holidaySchedule/holidaySchedule"


class _RedirectHandler(urllib.request.HTTPRedirectHandler):
    """Python 3.9 的 urllib 不支援 308；TWSE CDN 會用 308 + cookie。"""

    def http_error_308(self, req, fp, code, msg, headers):  # noqa: N802
        return self.http_error_302(req, fp, code, msg, headers)


class TwseApiError(RuntimeError):
    pass


class TwseRateLimited(TwseApiError):
    """TWSE WAF 安全性阻擋（307 + 安全頁），不是一般重定向。"""


def _num(value: Any) -> Optional[float]:
    text = str(value or "").strip().replace(",", "")
    if text in ("", "--", "-", "None"):
        return None
    try:
        return float(text)
    except ValueError:
        return None


@dataclass(frozen=True)
class HolidayEntry:
    date: date
    name: str
    weekday: str
    description: str


@dataclass(frozen=True)
class SectorIndexQuote:
    date: date
    name: str
    close: Optional[float]
    change: Optional[float]
    change_pct: Optional[float]


@dataclass(frozen=True)
class InstitutionalFlow:
    date: date
    symbol: str
    name: str
    foreign_net_shares: float
    trust_net_shares: float
    dealer_net_shares: float
    total_net_shares: float


@dataclass(frozen=True)
class SectorFlow:
    date: date
    sector: str
    name: str
    foreign_net_shares: float
    trust_net_shares: float
    dealer_net_shares: float
    total_net_shares: float
    net_value: Optional[float]
    coverage: int
    members: int


class TwseClient:
    def __init__(self, cache_dir: Optional[str | Path] = None, timeout: float = 20.0, retries: int = 2):
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.timeout = timeout
        self.retries = retries
        self._local = threading.local()

    def _opener(self):
        opener = getattr(self._local, "opener", None)
        if opener is None:
            opener = urllib.request.build_opener(
                urllib.request.HTTPCookieProcessor(CookieJar()),
                _RedirectHandler(),
            )
            self._local.opener = opener
        return opener

    def _cache_path(self, kind: str, day: date) -> Optional[Path]:
        if self.cache_dir is None:
            return None
        path = self.cache_dir / "raw" / day.isoformat() / f"{kind}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def fetch_json(self, url: str, kind: str, day: date) -> Dict[str, Any]:
        cache = self._cache_path(kind, day)
        if cache is not None and cache.exists():
            try:
                return json.loads(cache.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                pass
        last_error: Optional[Exception] = None
        for attempt in range(self.retries + 1):
            try:
                request = urllib.request.Request(
                    url,
                    headers={
                        "User-Agent": (
                            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                            "AppleWebKit/537.36 (KHTML, like Gecko) "
                            "Chrome/125.0 Safari/537.36"
                        ),
                        "Accept": "application/json,text/plain,*/*",
                        "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
                        "Referer": "https://www.twse.com.tw/zh/",
                    },
                )
                with self._opener().open(request, timeout=self.timeout) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                if cache is not None:
                    cache.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
                return payload
            except urllib.error.HTTPError as exc:
                try:
                    body = exc.read().decode("utf-8", errors="replace")
                except Exception:
                    body = ""
                if "FOR SECURITY REASONS" in body or "安全性考量" in body:
                    raise TwseRateLimited(
                        f"TWSE WAF blocked {kind} {day} (HTTP {exc.code}); stop and cooldown"
                    ) from exc
                last_error = exc
                if attempt < self.retries:
                    time.sleep(1.0 + attempt)
            except Exception as exc:  # pragma: no cover - network
                last_error = exc
                if attempt < self.retries:
                    time.sleep(1.0 + attempt)
        raise TwseApiError(f"TWSE fetch failed {kind} {day}: {last_error}")

    def sector_indices(self, day: date) -> List[SectorIndexQuote]:
        url = f"{SECTOR_INDEX_URL}?date={day.strftime('%Y%m%d')}&type=IND&response=json"
        return parse_sector_indices(self.fetch_json(url, "sector_index", day), day)

    def institutional(self, day: date) -> List[InstitutionalFlow]:
        url = f"{INSTITUTIONAL_URL}?date={day.strftime('%Y%m%d')}&selectType=ALL&response=json"
        return parse_institutional(self.fetch_json(url, "t86", day), day)

    def holidays(self, day: date) -> List[HolidayEntry]:
        return parse_holidays(self.fetch_json(HOLIDAY_URL, "holiday", day))


def parse_sector_indices(payload: Dict[str, Any], day: date) -> List[SectorIndexQuote]:
    if payload.get("stat") not in (None, "OK"):
        raise TwseApiError(f"TWSE sector index stat={payload.get('stat')}")
    tables = payload.get("tables") or []
    for table in tables:
        fields = table.get("fields") or []
        if "指數" not in fields or "收盤指數" not in fields:
            continue
        index_pos = fields.index("指數")
        close_pos = fields.index("收盤指數")
        change_pos = fields.index("漲跌點數") if "漲跌點數" in fields else None
        pct_pos = fields.index("漲跌百分比(%)") if "漲跌百分比(%)" in fields else None
        result = []
        for row in table.get("data") or []:
            if not row or len(row) <= max(index_pos, close_pos):
                continue
            name = str(row[index_pos]).strip()
            close = _num(row[close_pos])
            change = _num(row[change_pos]) if change_pos is not None else None
            pct = _num(row[pct_pos]) if pct_pos is not None else None
            result.append(SectorIndexQuote(day, name, close, change, pct))
        if result:
            return result
    return []


def parse_holidays(payload: Any) -> List[HolidayEntry]:
    if not isinstance(payload, list):
        raise TwseApiError("holidaySchedule payload is not a list")
    result = []
    for row in payload:
        raw = str(row.get("Date") or "").strip()
        if len(raw) != 7 or not raw.isdigit():
            continue
        roc_year = int(raw[:3])
        month = int(raw[3:5])
        day = int(raw[5:7])
        result.append(
            HolidayEntry(
                date=date(roc_year + 1911, month, day),
                name=str(row.get("Name") or ""),
                weekday=str(row.get("Weekday") or ""),
                description=str(row.get("Description") or ""),
            )
        )
    return sorted(result, key=lambda x: x.date)


def parse_institutional(payload: Dict[str, Any], day: date) -> List[InstitutionalFlow]:
    if payload.get("stat") not in (None, "OK"):
        raise TwseApiError(f"TWSE T86 stat={payload.get('stat')}")
    fields = payload.get("fields") or []
    if not fields:
        return []
    positions = {name: i for i, name in enumerate(fields)}

    def find(prefix: str) -> Optional[int]:
        for name, index in positions.items():
            if name.startswith(prefix):
                return index
        return None

    symbol_pos = find("證券代號")
    name_pos = find("證券名稱")
    foreign_pos = find("外陸資買賣超股數")
    trust_pos = find("投信買賣超股數")
    dealer_pos = find("自營商買賣超股數")
    total_pos = find("三大法人買賣超股數")
    required = [symbol_pos, name_pos, foreign_pos, trust_pos, dealer_pos, total_pos]
    if any(pos is None for pos in required):
        raise TwseApiError("T86 fields missing required institutional columns")
    rows = []
    for row in payload.get("data") or []:
        if not row or len(row) <= max(pos for pos in required if pos is not None):
            continue
        symbol = str(row[symbol_pos]).strip()
        if not re.fullmatch(r"\d{4}", symbol):
            continue
        rows.append(
            InstitutionalFlow(
                date=day,
                symbol=symbol,
                name=str(row[name_pos]).strip(),
                foreign_net_shares=_num(row[foreign_pos]) or 0.0,
                trust_net_shares=_num(row[trust_pos]) or 0.0,
                dealer_net_shares=_num(row[dealer_pos]) or 0.0,
                total_net_shares=_num(row[total_pos]) or 0.0,
            )
        )
    return rows


def aggregate_sector_flow(
    sector: SectorConfig,
    flows: Iterable[InstitutionalFlow],
    closes: Optional[Dict[str, float]] = None,
) -> SectorFlow:
    members = set(sector.symbols)
    selected = [f for f in flows if f.symbol in members]
    coverage = len(selected)
    foreign = sum(f.foreign_net_shares for f in selected)
    trust = sum(f.trust_net_shares for f in selected)
    dealer = sum(f.dealer_net_shares for f in selected)
    total = sum(f.total_net_shares for f in selected)
    net_value = None
    if closes:
        net_value = sum(f.total_net_shares * closes[f.symbol] for f in selected if f.symbol in closes)
    day = selected[0].date if selected else date.today()
    return SectorFlow(
        date=day,
        sector=sector.sector_id,
        name=sector.name,
        foreign_net_shares=foreign,
        trust_net_shares=trust,
        dealer_net_shares=dealer,
        total_net_shares=total,
        net_value=net_value,
        coverage=coverage,
        members=len(members),
    )
