#!/usr/bin/env python3
"""TAIFEX 指數期貨近月連續合約（TE/TF/TX/MTX/...）。"""

from __future__ import annotations

import argparse
import calendar
import csv
from datetime import date
from pathlib import Path

import pandas as pd


def third_wednesday(y: int, m: int) -> date:
    weeks = calendar.monthcalendar(y, m)
    days = [w[calendar.WEDNESDAY] for w in weeks if w[calendar.WEDNESDAY]]
    return date(y, m, days[2])


def read_rows(codes: set[str], raw_dir: str = "data/taifex/raw") -> pd.DataFrame:
    rows = []
    for path in sorted(Path(raw_dir).glob("*.csv")):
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
    parser.add_argument("--codes", default="TE,TF,TX,MTX,T5F,GTF,XIF")
    parser.add_argument("--cost-bps", type=float, default=2.0)
    parser.add_argument("--out", default="data/taifex/index")
    parser.add_argument("--raw-dir", default="data/taifex/raw")
    args = parser.parse_args()
    codes = {c.strip() for c in args.codes.split(",") if c.strip()}
    df = read_rows(codes, args.raw_dir)
    df["契約"] = df["契約"].str.strip()
    df["到期月份(週別)"] = df["到期月份(週別)"].str.strip()
    df = df[df["交易時段"] == "一般"]
    df = df[df["到期月份(週別)"].str.fullmatch(r"\d{6}", na=False)]
    df["date"] = pd.to_datetime(df["交易日期"], format="%Y/%m/%d")
    for src, dst in [("收盤價", "close"), ("開盤價", "open"), ("最高價", "high"), ("最低價", "low"), ("成交量", "volume"), ("未沖銷契約數", "oi")]:
        df[dst] = pd.to_numeric(df[src], errors="coerce")
    df = df[df.close > 0].copy()
    df["year"] = df["到期月份(週別)"].str[:4].astype(int)
    df["month"] = df["到期月份(週別)"].str[4:].astype(int)
    df["expiry"] = pd.to_datetime([third_wednesday(y, m) for y, m in zip(df.year, df.month)])
    df = df[df.expiry >= df.date]
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    for code, sec in df.groupby("契約"):
        rows = []
        for day, g in sec.groupby("date"):
            g = g.sort_values(["expiry", "volume"], ascending=[True, False])
            rows.append(g.iloc[0])
        front = pd.DataFrame(rows).sort_values("date").reset_index(drop=True)
        front.to_csv(out / f"{code}_front.csv", index=False, encoding="utf-8")
        rolls = front[front["expiry"] != front["expiry"].shift(1)][["date", "expiry", "到期月份(週別)"]].reset_index(drop=True)
        rolls.to_csv(out / f"{code}_rolls.csv", index=False, encoding="utf-8")
        roll_dates = set(rolls.date)
        front["raw_ret"] = front.close.pct_change().fillna(0)
        front["adj_ret"] = front.raw_ret
        for i, r in front.iterrows():
            if r.date in roll_dates:
                front.loc[i, "adj_ret"] = -args.cost_bps / 10000.0
        adj = [float(front.close.iloc[0])]
        for r in front.adj_ret.iloc[1:]:
            adj.append(adj[-1] * (1 + r))
        front["adj_close"] = adj
        factor = front.adj_close / front.close
        for col in ("open", "high", "low"):
            front[col] = front[col] * factor
        result = front[["date", "open", "high", "low", "close", "adj_close", "volume", "oi", "expiry", "到期月份(週別)"]].copy()
        result["close"] = result.adj_close
        result.to_csv(out / f"{code}_rolladj.csv", index=False, encoding="utf-8")
        print(code, len(front), front.date.min().date(), front.date.max().date(), "rolls", len(rolls))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
