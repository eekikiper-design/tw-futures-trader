"""資料品質 gate（P1）。

用途：在回測/啟動前，先檢查 CSV 歷史資料品質；低於門檻直接拒絕，
避免用壞資料產生訊號或回測結果。
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Iterable, List, Optional

from .config import Config
from .quality import QualityReport, check_csv


class QualityGateError(RuntimeError):
    pass


def csv_quality_reports(
    config: Config,
    start: Optional[date] = None,
    end: Optional[date] = None,
    interval_min: Optional[int] = None,
) -> List[QualityReport]:
    # CSV 一律是 1 分 K；gate 應檢查原始資料，而不是回測週期
    interval = interval_min or 1
    reports: List[QualityReport] = []
    for symbol in config.symbols:
        path = Path(config.data.csv_dir) / f"{symbol.underlying}.csv"
        if not path.exists():
            reports.append(
                QualityReport(
                    symbol=symbol.underlying,
                    source=f"csv:{path}",
                    rows=0, expected_bars=0, missing_bars=0, duplicates=0,
                    invalid_ohlc=0, zero_volume=0, gaps=0,
                    first_ts=None, last_ts=None, score=0.0,
                    warnings=[f"找不到資料檔：{path}"],
                )
            )
            continue
        reports.append(
            check_csv(path, symbol=symbol.underlying, start=start, end=end, interval_min=interval)
        )
    return reports


def enforce_csv_quality(
    config: Config,
    start: Optional[date] = None,
    end: Optional[date] = None,
    min_score: Optional[float] = None,
    interval_min: Optional[int] = None,
) -> List[QualityReport]:
    threshold = float(
        min_score if min_score is not None else config.data.quality_min_score
    )
    reports = csv_quality_reports(config, start=start, end=end, interval_min=interval_min)
    failures = [report for report in reports if report.score < threshold]
    if failures:
        detail = "；".join(
            f"{report.symbol}={report.score:.1f}（{', '.join(report.warnings) or '品質不足'}）"
            for report in failures
        )
        raise QualityGateError(
            f"資料品質未達門檻 {threshold:.1f}：{detail}。"
            "請先修正資料，或加 --no-quality-gate 明確略過。"
        )
    return reports


def preflight_cached_quality(
    config: Config,
    min_score: Optional[float] = None,
) -> List[QualityReport]:
    """paper/live 啟動前的快取資料檢查。

    只檢查 data/bars 內已存在的 CSV；即時串流本身的品質監控是下一步。
    """
    threshold = float(
        min_score if min_score is not None else config.data.quality_min_score
    )
    reports: List[QualityReport] = []
    for symbol in config.symbols:
        path = Path(config.data.csv_dir) / f"{symbol.underlying}.csv"
        if not path.exists():
            continue
        report = check_csv(path, symbol=symbol.underlying, interval_min=1)
        reports.append(report)
        if report.score < threshold:
            raise QualityGateError(
                f"{symbol.underlying} 快取資料品質 {report.score:.1f} < {threshold:.1f}；"
                "請先更新/清理資料，或加 --no-quality-gate。"
            )
    return reports
