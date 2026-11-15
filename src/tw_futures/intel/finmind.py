"""FinMind 三大法人 adapter（historical backfill）。

只使用 TaiwanStockInstitutionalInvestorsBuySell 的 long format：
date, stock_id, buy, name, sell
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, Iterable, List, Optional

from .twse import InstitutionalFlow

BASE_URL = "https://api.finmindtrade.com/api/v4/data"
USAGE_URL = "https://api.web.finmindtrade.com/v2/user_info"


class FinMindError(RuntimeError):
    pass


class FinMindRateLimited(FinMindError):
    pass


@dataclass
class FinMindUsage:
    user_count: int
    api_request_limit: int


class FinMindClient:
    def __init__(self, token: Optional[str] = None, timeout: float = 60.0):
        self.token = token or os.environ.get("FINMIND_TOKEN", "")
        if not self.token:
            raise FinMindError("缺少 FINMIND_TOKEN（請在本機 .env 設定）")
        self.timeout = timeout

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/json",
            "User-Agent": "tw-futures-trader/0.40",
        }

    def usage(self) -> FinMindUsage:
        request = urllib.request.Request(USAGE_URL, headers=self._headers())
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise FinMindError(f"FinMind usage HTTP {exc.code}") from exc
        return FinMindUsage(
            user_count=int(payload.get("user_count") or 0),
            api_request_limit=int(payload.get("api_request_limit") or 0),
        )

    def fetch_price(self, symbol: str, start: date, end: date) -> List[Dict[str, Any]]:
        params = {
            "dataset": "TaiwanStockPrice",
            "data_id": symbol,
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
        }
        url = f"{BASE_URL}?{urllib.parse.urlencode(params)}"
        request = urllib.request.Request(url, headers=self._headers())
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 402:
                raise FinMindRateLimited("FinMind API request limit exceeded (402)") from exc
            raise FinMindError(f"FinMind HTTP {exc.code} for price {symbol}") from exc
        if int(payload.get("status") or 0) != 200:
            raise FinMindError(f"FinMind status={payload.get('status')} msg={payload.get('msg')}")
        return parse_finmind_price(payload.get("data") or [], symbol)

    def fetch_institutional(self, symbol: str, start: date, end: date) -> List[InstitutionalFlow]:
        params = {
            "dataset": "TaiwanStockInstitutionalInvestorsBuySell",
            "data_id": symbol,
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
        }
        url = f"{BASE_URL}?{urllib.parse.urlencode(params)}"
        request = urllib.request.Request(url, headers=self._headers())
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 402:
                raise FinMindRateLimited("FinMind API request limit exceeded (402)") from exc
            raise FinMindError(f"FinMind HTTP {exc.code} for {symbol}") from exc
        if int(payload.get("status") or 0) != 200:
            raise FinMindError(f"FinMind status={payload.get('status')} msg={payload.get('msg')}")
        return parse_finmind_long(payload.get("data") or [], symbol)


def parse_finmind_price(rows: Iterable[Dict[str, Any]], symbol: str) -> List[Dict[str, Any]]:
    result = []
    for row in rows:
        if not all(k in row for k in ("date", "open", "max", "min", "close")):
            continue
        result.append(
            {
                "date": str(row["date"]),
                "symbol": symbol,
                "open": float(row["open"]),
                "high": float(row["max"]),
                "low": float(row["min"]),
                "close": float(row["close"]),
                "volume": float(row.get("Trading_Volume") or 0.0),
            }
        )
    return sorted(result, key=lambda x: x["date"])


def parse_finmind_long(rows: Iterable[Dict[str, Any]], symbol: str) -> List[InstitutionalFlow]:
    """把 FinMind long rows 轉成 T86 相容的 InstitutionalFlow。

    Dealer:
    - 若該日有 legacy `Dealer`，用 `Dealer`。
    - 否則用 `Dealer_self` + `Dealer_Hedging`。
    - `Foreign_Dealer_Self` 不併入 foreign（T86 外資不含外資自營商）。
    """
    by_date: Dict[str, Dict[str, float]] = {}
    names_by_date: Dict[str, set] = {}
    for row in rows:
        day = str(row.get("date") or "")
        name = str(row.get("name") or "")
        if not day or not name:
            continue
        buy = float(row.get("buy") or 0.0)
        sell = float(row.get("sell") or 0.0)
        by_date.setdefault(day, {})[name] = by_date.setdefault(day, {}).get(name, 0.0) + buy - sell
        names_by_date.setdefault(day, set()).add(name)
    result: List[InstitutionalFlow] = []
    for day, nets in sorted(by_date.items()):
        names = names_by_date[day]
        foreign = nets.get("Foreign_Investor", 0.0)
        trust = nets.get("Investment_Trust", 0.0)
        if "Dealer" in names:
            dealer = nets.get("Dealer", 0.0)
        else:
            dealer = nets.get("Dealer_self", 0.0) + nets.get("Dealer_Hedging", 0.0)
        total = foreign + trust + dealer
        result.append(
            InstitutionalFlow(
                date=date.fromisoformat(day),
                symbol=symbol,
                name=symbol,
                foreign_net_shares=foreign,
                trust_net_shares=trust,
                dealer_net_shares=dealer,
                total_net_shares=total,
            )
        )
    return result
