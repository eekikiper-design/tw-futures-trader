"""T86 歷史批次下載器（可續傳、只存標準化欄位）。"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

import pandas as pd

from ..research import SectorRegistry
from .twse import InstitutionalFlow, SectorFlow, TwseApiError, aggregate_sector_flow


@dataclass
class DownloadSummary:
    downloaded: List[str] = field(default_factory=list)
    skipped: List[str] = field(default_factory=list)
    failed: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "downloaded": len(self.downloaded),
            "skipped": len(self.skipped),
            "failed": len(self.failed),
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

    def download(self, start: date, end: date, max_days: Optional[int] = None) -> DownloadSummary:
        summary = DownloadSummary()
        cursor = start
        processed = 0
        while cursor <= end:
            if cursor.weekday() >= 5:
                cursor += timedelta(days=1)
                continue
            if max_days is not None and processed >= max_days:
                break
            processed += 1
            path = self.path_for(cursor)
            if path.exists() and not self.force:
                summary.skipped.append(cursor.isoformat())
                cursor += timedelta(days=1)
                continue
            try:
                flows = self.client.institutional(cursor)
                count = self._write_day(cursor, flows)
                if count == 0:
                    summary.failed[cursor.isoformat()] = "no matching sector symbols"
                else:
                    summary.downloaded.append(cursor.isoformat())
            except TwseApiError as exc:
                summary.failed[cursor.isoformat()] = str(exc)
            except Exception as exc:  # pragma: no cover - network
                summary.failed[cursor.isoformat()] = f"{type(exc).__name__}: {exc}"
            time.sleep(max(0.0, self.sleep_sec))
            cursor += timedelta(days=1)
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
