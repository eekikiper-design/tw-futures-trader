#!/usr/bin/env python3
"""偵測「換月 / 近到期流動性異常」日，輸出給回測與日報排除用。

原理：富台指（TWN）近月合約接近到期時流動性枯竭，隔夜會出現
「TWN 自己跳 2% 以上、但台指期（TXF）沒同步（<1%）」的假跳空。
這不是真實行情，會餵給價差策略假訊號，必須排除。

輸出：data/sgx/twn/twn_roll_days.csv
  - 2021~2023：沿用 twn_frontmonth.csv 的換月日
  - 2024~2026：由隔夜跳空特徵偵測（TWN 跳 >2% 且 TXF 同步 <1%）

用法：python scripts/detect_roll_days.py
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
GAP_TWN = 0.02      # TWN 隔夜跳空門檻（>2%）
GAP_TXF = 0.01      # TXF 同步門檻（<1%，代表 TXF 沒跟著跳）


def _load(files: list[Path], col: str) -> pd.Series:
    parts = []
    for p in files:
        if p.exists():
            s = pd.read_csv(p, parse_dates=[col]).set_index(col)
            parts.append(s.iloc[:, 0] if s.ndim == 2 else s)
    out = pd.concat(parts)
    return out[~out.index.duplicated(keep="last")].sort_index()


def main() -> int:
    twn = _load([ROOT / "data/sgx/twn/twn_1min_ext.csv",
                 ROOT / "data/sgx/twn/twn_1min.csv"], "ts")
    txf = _load([ROOT / "data/intraday/TXF_1min_ext.csv",
                 ROOT / "data/intraday/TXF_1min.csv"], "time")

    roll_days: set[str] = set()

    # 2021~2023：用 frontmonth.csv 的換月日
    fm_path = ROOT / "data/sgx/twn/twn_frontmonth.csv"
    if fm_path.exists():
        fm = pd.read_csv(fm_path, parse_dates=["date"]).set_index("date")["front_month"]
        for d in fm.index[fm != fm.shift(1)]:
            if d.year <= 2023:
                roll_days.add(str(pd.Timestamp(d).date()))

    # 2024~2026：隔夜跳空偵測
    twn_c = twn.resample("D").last().dropna()
    twn_o = twn.resample("D").first().dropna()
    txf_c = txf.resample("D").last().dropna()
    txf_o = txf.resample("D").first().dropna()
    common = twn_o.index.intersection(twn_c.index).intersection(txf_o.index).intersection(txf_c.index)
    for d in common:
        if d.year < 2024:
            continue
        prev = d - pd.Timedelta(days=1)
        if prev not in twn_c.index or prev not in txf_c.index:
            continue
        twn_gap = abs(twn_o.loc[d] - twn_c.loc[prev]) / twn_c.loc[prev]
        txf_gap = abs(txf_o.loc[d] - txf_c.loc[prev]) / txf_c.loc[prev]
        if twn_gap > GAP_TWN and txf_gap < GAP_TXF:
            roll_days.add(str(d.date()))

    out = ROOT / "data/sgx/twn/twn_roll_days.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    lines = sorted(roll_days)
    out.write_text("date\n" + "\n".join(lines) + "\n", encoding="utf-8")
    n24 = sum(1 for d in lines if d >= "2024")
    print(f"換月/異常日共 {len(lines)} 天（2024 後偵測 {n24} 天）→ {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
