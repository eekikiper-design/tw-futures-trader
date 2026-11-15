#!/usr/bin/env python3
"""TAIFEX 股票期貨近月連續合約（官方日資料）。"""

from __future__ import annotations

import calendar
import csv
import re
from datetime import date
from pathlib import Path

import pandas as pd


def third_wednesday(y: int, m: int) -> date:
    weeks = calendar.monthcalendar(y, m)
    days = [w[calendar.WEDNESDAY] for w in weeks if w[calendar.WEDNESDAY]]
    return date(y, m, days[2])


def parse_raw(raw_dir: Path) -> pd.DataFrame:
    frames = []
    for path in sorted(raw_dir.glob("*.csv")):
        try:
            with path.open(encoding="big5", newline="") as fh:
                reader = csv.reader(fh)
                header = [c.strip() for c in next(reader)]
                rows = [dict(zip(header, row)) for row in reader]
            frames.append(pd.DataFrame(rows))
        except Exception as exc:
            print("skip", path, exc)
    if not frames:
        raise SystemExit("no raw files")
    df = pd.concat(frames, ignore_index=True)
    df["契約"] = df["契約"].str.strip()
    df["到期月份(週別)"] = df["到期月份(週別)"].str.strip()
    df = df[(df["交易時段"] == "一般")]
    df = df[df["到期月份(週別)"].str.fullmatch(r"\d{6}", na=False)]
    df = df[df["契約"].isin(MAP.keys())]
    return df


def main() -> int:
    global MAP
    mapping = pd.read_csv("data/universe/futures_availability.csv", dtype={"symbol": str, "futures_code": str})
    mapping = mapping[mapping.futures_code.notna()]
    MAP = dict(zip(mapping.futures_code, mapping.symbol))
    df = parse_raw(Path("data/taifex/raw"))
    df["date"] = pd.to_datetime(df["交易日期"], format="%Y/%m/%d")
    df["close"] = pd.to_numeric(df["收盤價"], errors="coerce")
    df["open"] = pd.to_numeric(df["開盤價"], errors="coerce")
    df["high"] = pd.to_numeric(df["最高價"], errors="coerce")
    df["low"] = pd.to_numeric(df["最低價"], errors="coerce")
    df["volume"] = pd.to_numeric(df["成交量"], errors="coerce")
    df["symbol"] = df["契約"].map(MAP)
    df = df[df.close > 0].copy()
    df["year"] = df["到期月份(週別)"].str[:4].astype(int)
    df["month"] = df["到期月份(週別)"].str[4:].astype(int)
    df["expiry"] = pd.to_datetime([third_wednesday(y, m) for y, m in zip(df.year, df.month)])
    df = df[df["expiry"] >= df["date"]]
    out = Path("data/taifex/continuous"); out.mkdir(parents=True, exist_ok=True)
    for symbol, sec in df.groupby("symbol"):
        rows = []
        for day, g in sec.groupby("date"):
            g = g.sort_values(["expiry", "volume"], ascending=[True, False])
            rows.append(g.iloc[0])
        front = pd.DataFrame(rows).sort_values("date").reset_index(drop=True)
        # continuous adjustment
        factor = 1.0
        adjusted = []
        prev = None
        for _, r in front.iterrows():
            if prev is not None and r["契約"] != prev["契約"]:
                factor *= float(prev["_adj"]) / float(r["close"])
            adjusted.append({**r, "_adj": float(r["close"]) * factor})
            prev = r
        f = pd.DataFrame(adjusted).sort_values("date")
        f["adj_factor"] = f["_adj"] / f["close"]
        for col in ("open", "high", "low"):
            f[col] = f[col] * f.adj_factor
        f["adj_close"] = f["_adj"]
        f[["date", "symbol", "契約", "open", "high", "low", "close", "adj_close", "volume", "expiry"]].rename(columns={"契約": "contract"}).to_csv(out / f"{symbol}.csv", index=False, encoding="utf-8")
        print(symbol, len(f), f.date.min().date(), f.date.max().date())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
