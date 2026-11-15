#!/usr/bin/env python3
"""2022 弱點 + recovery 小部位（0/25/50%）分析。"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, "scripts")
from regime_reentry import load_snapshots, target_at  # noqa: E402
from sector_stops import load_prices, metrics, simulate  # noqa: E402


def run(
    snapshots_path: str,
    price_dir: str,
    start: str,
    end: str,
    recovery_exposure: float,
    index: str = "TAIEX",
) -> tuple[pd.Series, dict]:
    snapshots = load_snapshots(snapshots_path)
    snap_dates = pd.DatetimeIndex(sorted(snapshots))
    dates = pd.DatetimeIndex(pd.read_csv("data/finmind/market/TAIEX.csv", parse_dates=["date"])["date"])
    dates = dates[(dates >= start) & (dates <= end)].sort_values()
    close = pd.read_csv(f"data/finmind/market/{index}.csv", parse_dates=["date"]).set_index("date")["close"].reindex(dates).ffill()
    sma20 = close.rolling(20, min_periods=10).mean()
    sma100 = close.rolling(100, min_periods=50).mean()
    bull = (close > sma100) & (sma100 > sma100.shift(10))
    recovery = (close > sma20) & ~bull
    bull = bull.shift(1).fillna(False).astype(bool)
    recovery = recovery.shift(1).fillna(False).astype(bool)
    normal_dates = set(dates[::20])
    symbols = sorted({s for v in snapshots.values() for s in v})
    prices = load_prices(Path(price_dir), symbols)
    targets, exposures = {}, {}
    last = []
    for i, day in enumerate(dates):
        key = day.strftime("%Y-%m-%d")
        if bull.iloc[i]:
            if day in normal_dates:
                last, _ = target_at(day, snap_dates, snapshots, last)
                targets[key] = last
                exposures[key] = 1.0
        elif recovery.iloc[i]:
            if day in normal_dates:
                last, _ = target_at(day, snap_dates, snapshots, last)
                targets[key] = last if recovery_exposure > 0 else []
                exposures[key] = recovery_exposure
        else:
            if last:
                targets[key] = []
                last = []
    # daily bear exit
    last = []
    for day in dates:
        key = day.strftime("%Y-%m-%d")
        if day in targets:
            last = targets[key]
        elif not bull.loc[day] and not recovery.loc[day] and last:
            targets[key] = []
            last = []
    daily, _ = simulate(prices, dates, set(pd.to_datetime(list(targets))), targets, 0.12, 0.12, 5.0, exposures=exposures)
    return daily, metrics(daily)


def main() -> int:
    rows = []
    for label, args in [
        ("2015-2022", ("data/asof/asof_leaders.csv", "data/asof/prices", "2015-01-05", "2022-12-30")),
        ("2024-2026", ("data/asof/asof_leaders_2023_2026.csv", "data/asof/prices_2023_2026", "2024-01-02", "2026-11-13")),
    ]:
        for exp in (0.0, 0.25, 0.5):
            daily, m = run(*args, recovery_exposure=exp)
            rows.append({"period": label, "recovery_exposure": exp, **m})
            out = Path("reports/recovery"); out.mkdir(parents=True, exist_ok=True)
            daily.to_csv(out / f"{label}_{int(exp*100)}.csv", encoding="utf-8")
    frame = pd.DataFrame(rows)
    frame.to_csv("reports/recovery/summary.csv", index=False, encoding="utf-8")
    print(frame.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
