#!/usr/bin/env python3
"""從 TAIFEX raw 建每日各到期月份 term structure。"""

from __future__ import annotations

import argparse
import calendar
import csv
from datetime import date
from pathlib import Path

import pandas as pd

CODES = {"TX", "TF", "XIF", "GTF"}


def third_wednesday(y: int, m: int) -> date:
    weeks = calendar.monthcalendar(y, m)
    days = [w[calendar.WEDNESDAY] for w in weeks if w[calendar.WEDNESDAY]]
    return date(y, m, days[2])


def read_rows(codes: set[str]) -> pd.DataFrame:
    rows = []
    for path in sorted(Path("data/taifex/raw").glob("*.csv")):
        with path.open(encoding="big5", newline="") as fh:
            reader = csv.reader(fh)
            header = [c.strip() for c in next(reader, [])]
            for row in reader:
                if len(row) < 18:
                    continue
                code = str(row[1]).strip()
                if code not in codes:
                    continue
                rows.append(dict(zip(header, row)))
    return pd.DataFrame(rows)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--codes", default="TX,TF,XIF,GTF")
    parser.add_argument("--out", default="data/taifex/index")
    args = parser.parse_args()
    codes = {c.strip() for c in args.codes.split(",") if c.strip()}
    df = read_rows(codes)
    df["契約"] = df["契約"].str.strip()
    df["到期月份(週別)"] = df["到期月份(週別)"].str.strip()
    df = df[(df["交易時段"] == "一般") & df["到期月份(週別)"].str.fullmatch(r"\d{6}", na=False)]
    df["date"] = pd.to_datetime(df["交易日期"], format="%Y/%m/%d")
    for src, dst in [("收盤價", "close"), ("成交量", "volume"), ("未沖銷契約數", "oi")]:
        df[dst] = pd.to_numeric(df[src], errors="coerce")
    df = df[df.close > 0].copy()
    df["year"] = df["到期月份(週別)"].str[:4].astype(int)
    df["month"] = df["到期月份(週別)"].str[4:].astype(int)
    df["expiry"] = pd.to_datetime([third_wednesday(y, m) for y, m in zip(df.year, df.month)])
    df = df[df.expiry >= df.date]
    # 同一日/契約/到期只留成交量最大的一筆
    df = df.sort_values("volume", ascending=False).drop_duplicates(["契約", "date", "expiry"], keep="first")
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    for code, sec in df.groupby("契約"):
        term = sec[["date", "expiry", "close", "volume", "oi"]].sort_values(["date", "expiry"])
        term.to_csv(out / f"{code}_term.csv", index=False, encoding="utf-8")
        print(code, len(term), term.date.min().date(), term.date.max().date(), "expiries", term.expiry.nunique())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
