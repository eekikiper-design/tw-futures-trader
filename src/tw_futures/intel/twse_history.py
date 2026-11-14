"""T86 歷史批次下載器（可續傳、只存標準化欄位）。"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

import pandas as pd

from ..research import SectorRegistry
from .twse import InstitutionalFlow, SectorFlow, TwseApiError, TwseRateLimited, aggregate_sector_flow


@dataclass
class DownloadSummary:
    downloaded: List[str] = field(default_factory=list)
    skipped: List[str] = field(default_factory=list)
    failed: Dict[str, str] = field(default_factory=dict)
    stopped_reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "downloaded": len(self.downloaded),
            "skipped": len(self.skipped),
            "failed": len(self.failed),
            "stopped_reason": self.stopped_reason,
            "downloaded_dates": self.downloaded,
            "failed_dates": self.failed,
        }


class T86HistoryDownloader:
    def __init__(
        self,
        client: Any,
        registry: SectorRegistry,
        output_dir: str | Path,
        symbols: Optional[Iterable[str]] = None,
        sleep_sec: float = 1.0,
        force: bool = False,
    ):
        self.client = client
        self.registry = registry
        self.output_dir = Path(output_dir)
        self.symbols = set(symbols) if symbols is not None else {
            m.symbol for s in registry.all() for m in s.members
        }
        self.sleep_sec = sleep_sec
        self.force = force
        self.t86_dir = self.output_dir / "t86"
        self.t86_dir.mkdir(parents=True, exist_ok=True)

    def path_for(self, day: date) -> Path:
        return self.t86_dir / f"{day.isoformat()}.csv"

    def _write_day(self, day: date, flows: Sequence[InstitutionalFlow]) -> int:
        rows = [
            {
                "date": day.isoformat(),
                "symbol": f.symbol,
                "name": f.name,
                "foreign_net_shares": f.foreign_net_shares,
                "trust_net_shares": f.trust_net_shares,
                "dealer_net_shares": f.dealer_net_shares,
                "total_net_shares": f.total_net_shares,
            }
            for f in flows
            if f.symbol in self.symbols
        ]
        if not rows:
            return 0
        path = self.path_for(day)
        tmp = path.with_suffix(".tmp")
        pd.DataFrame(rows).to_csv(tmp, index=False, encoding="utf-8")
        tmp.replace(path)
        return len(rows)

    def _fetch_day(self, day: date) -> tuple[str, str, Optional[str]]:
        path = self.path_for(day)
        if path.exists() and not self.force:
            return "skipped", day.isoformat(), None
        try:
            flows = self.client.institutional(day)
            count = self._write_day(day, flows)
            if count == 0:
                return "failed", day.isoformat(), "no matching sector symbols"
            return "downloaded", day.isoformat(), None
        except TwseRateLimited as exc:
            return "failed", day.isoformat(), f"WAF: {exc}"
        except TwseApiError as exc:
            return "failed", day.isoformat(), str(exc)
        except Exception as exc:  # pragma: no cover - network
            return "failed", day.isoformat(), f"{type(exc).__name__}: {exc}"

    def download(
        self,
        start: date,
        end: date,
        max_days: Optional[int] = None,
        workers: int = 1,
    ) -> DownloadSummary:
        summary = DownloadSummary()
        dates: List[date] = []
        cursor = start
        while cursor <= end:
            if cursor.weekday() < 5:
                dates.append(cursor)
                if max_days is not None and len(dates) >= max_days:
                    break
            cursor += timedelta(days=1)

        if workers <= 1:
            for day in dates:
                status, key, error = self._fetch_day(day)
                if status == "downloaded":
                    summary.downloaded.append(key)
                elif status == "skipped":
                    summary.skipped.append(key)
                else:
                    summary.failed[key] = error or "unknown"
                    if error and error.startswith("WAF:"):
                        summary.stopped_reason = error
                        break
                time.sleep(max(0.0, self.sleep_sec))
            return summary

        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            futures = {pool.submit(self._fetch_day, day): day for day in dates}
            for future in as_completed(futures):
                status, key, error = future.result()
                if status == "downloaded":
                    summary.downloaded.append(key)
                elif status == "skipped":
                    summary.skipped.append(key)
                else:
                    summary.failed[key] = error or "unknown"
                    if error and error.startswith("WAF:"):
                        summary.stopped_reason = error
        summary.downloaded.sort()
        summary.skipped.sort()
        return summary

    def consolidate(self) -> Path:
        frames = []
        for path in sorted(self.t86_dir.glob("*.csv")):
            try:
                frames.append(pd.read_csv(path))
            except Exception:
                continue
        target = self.output_dir / "t86_all.csv"
        if not frames:
            return target
        frame = pd.concat(frames, ignore_index=True)
        frame = frame.drop_duplicates(["date", "symbol"], keep="last").sort_values(["date", "symbol"])
        frame.to_csv(target, index=False, encoding="utf-8")
        return target

    def build_sector_flows(self, close_series: Dict[str, pd.Series]) -> Path:
        frames = []
        for path in sorted(self.t86_dir.glob("*.csv")):
            try:
                raw = pd.read_csv(path)
                day = date.fromisoformat(str(raw["date"].iloc[0]))
            except Exception:
                continue
            flows = [
                InstitutionalFlow(
                    date=day,
                    symbol=str(row["symbol"]),
                    name=str(row.get("name") or ""),
                    foreign_net_shares=float(row.get("foreign_net_shares") or 0.0),
                    trust_net_shares=float(row.get("trust_net_shares") or 0.0),
                    dealer_net_shares=float(row.get("dealer_net_shares") or 0.0),
                    total_net_shares=float(row.get("total_net_shares") or 0.0),
                )
                for _, row in raw.iterrows()
            ]
            closes = {}
            cutoff = pd.Timestamp(day)
            for symbol, series in close_series.items():
                subset = series.loc[:cutoff]
                if not subset.empty:
                    closes[symbol] = float(subset.iloc[-1])
            for sector in self.registry.all():
                agg = aggregate_sector_flow(sector, flows, closes=closes)
                frames.append(
                    {
                        "date": day.isoformat(),
                        "sector": sector.sector_id,
                        "name": sector.name,
                        "twse_index": sector.twse_index,
                        "foreign_net_shares": agg.foreign_net_shares,
                        "trust_net_shares": agg.trust_net_shares,
                        "dealer_net_shares": agg.dealer_net_shares,
                        "total_net_shares": agg.total_net_shares,
                        "net_value": agg.net_value,
                        "coverage": f"{agg.coverage}/{agg.members}",
                    }
                )
        target = self.output_dir / "sector_flows.csv"
        if frames:
            frame = pd.DataFrame(frames).drop_duplicates(["date", "sector"], keep="last")
            frame.sort_values(["date", "sector"]).to_csv(target, index=False, encoding="utf-8")
        return target
