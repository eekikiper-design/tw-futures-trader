#!/usr/bin/env python3
"""TAIFEX 股票期貨近月連續合約（官方日資料）。"""

from __future__ import annotations

import calendar
import csv
from datetime import date
from pathlib import Path

import pandas as pd


def third_wednesday(y: int, m: int) -> date:
    weeks = calendar.monthcalendar(y, m)
    days = [w[calendar.WEDNESDAY] for w in weeks if w[calendar.WEDNESDAY]]
    return date(y, m, days[2])


def candidates(root: str) -> set[str]:
    root = str(root).strip()
    out = {root, root + "F"}
    if root and root[-1].isdigit():
        out.add(root[:-1] + "F")
        out.add(root[:-1] + "1")
        out.add(root[:-1] + "2")
    return out


def build_mapping(raw_dir: Path) -> dict[str, str]:
    codes = set()
    for path in sorted(raw_dir.glob("*.csv")):
        with path.open(encoding="big5", newline="") as fh:
            reader = csv.reader(fh)
            next(reader, None)
            for row in reader:
                if len(row) > 1:
                    codes.add(str(row[1]).strip())
    universe = pd.read_csv("data/asof/universe.csv", dtype={"symbol": str, "futures_code": str})
    mapping, collisions = {}, {}
    for _, row in universe.iterrows():
        found = sorted(c for c in candidates(row.futures_code) if c in codes)
        if not found:
            continue
        found.sort(key=lambda c: (not c.endswith("F"), len(c)))
        code = found[0]
        if code in mapping and mapping[code] != row.symbol:
            collisions.setdefault(code, []).append(row.symbol)
        mapping[code] = row.symbol
    pd.DataFrame([{"contract": k, "symbol": v} for k, v in mapping.items()]).to_csv("data/taifex/contract_map.csv", index=False, encoding="utf-8")
    if collisions:
        print("collisions", collisions)
    print("mapping", len(mapping))
    return mapping


def parse_raw(raw_dir: Path, mapping: dict[str, str]) -> pd.DataFrame:
    rows = []
    for path in sorted(raw_dir.glob("*.csv")):
        with path.open(encoding="big5", newline="") as fh:
            reader = csv.reader(fh)
            header = [c.strip() for c in next(reader, [])]
            for row in reader:
                if len(row) < 18:
                    continue
                code = str(row[1]).strip()
                if code not in mapping:
                    continue
                rows.append({header[i]: row[i] for i in range(min(len(header), len(row)))})
    print("filtered rows", len(rows))
    return pd.DataFrame(rows)


def main() -> int:
    raw = Path("data/taifex/raw")
    mapping = build_mapping(raw)
    df = parse_raw(raw, mapping)
    df["契約"] = df["契約"].str.strip()
    df["到期月份(週別)"] = df["到期月份(週別)"].str.strip()
    df = df[df["交易時段"] == "一般"]
    df = df[df["到期月份(週別)"].str.fullmatch(r"\d{6}", na=False)]
    df["date"] = pd.to_datetime(df["交易日期"], format="%Y/%m/%d")
    for src, dst in [("收盤價", "close"), ("開盤價", "open"), ("最高價", "high"), ("最低價", "low"), ("成交量", "volume"), ("未沖銷契約數", "oi")]:
        df[dst] = pd.to_numeric(df[src], errors="coerce")
    df["symbol"] = df["契約"].map(mapping)
    df = df[df.close > 0].copy()
    df["year"] = df["到期月份(週別)"].str[:4].astype(int)
    df["month"] = df["到期月份(週別)"].str[4:].astype(int)
    df["expiry"] = pd.to_datetime([third_wednesday(y, m) for y, m in zip(df.year, df.month)])
    df = df[df["expiry"] >= df["date"]]
    out = Path("data/taifex/continuous"); out.mkdir(parents=True, exist_ok=True)
    done = 0
    for symbol, sec in df.groupby("symbol"):
        rows = []
        for day, g in sec.groupby("date"):
            g = g.sort_values(["expiry", "volume"], ascending=[True, False])
            rows.append(g.iloc[0])
        front = pd.DataFrame(rows).sort_values("date").reset_index(drop=True)
        factor = 1.0
        adjusted = []
        prev = None
        for _, r in front.iterrows():
            if prev is not None and r["契約"] != prev["契約"]:
                factor *= float(prev["_adj"]) / float(r["close"])
            adjusted.append({**r, "_adj": float(r["close"]) * factor})
            prev = r
        f = pd.DataFrame(adjusted).sort_values("date")
        f["adj_close"] = f["_adj"]
        for col in ("open", "high", "low"):
            f[col] = f[col] * (f.adj_close / f.close)
        f[["date", "symbol", "契約", "open", "high", "low", "close", "adj_close", "volume", "oi", "expiry"]].rename(columns={"契約": "contract"}).to_csv(out / f"{symbol}.csv", index=False, encoding="utf-8")
        done += 1
    print("continuous files", done)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
