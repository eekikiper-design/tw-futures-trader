#!/usr/bin/env python3
"""回補歷史日報：用 1 分 K 資料，把指定月份的每一天補上「市場回顧」日報。

歷史日沒有即時監控（spread_monitor.csv 是監控上線後才開始累積），所以補記的日報：
  §1 市場價差（TXF/TWN 開高低收 + spread/Z）由 1 分 K 重算
  其餘段落標「歷史補記，無即時監控」

用法：
  python scripts/backfill_daily.py --month 2026-12     # 補整月
  python scripts/backfill_daily.py --month 2026-12 --overwrite  # 覆蓋既有
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from twn_clean import clean_fake_ticks

ROOT = Path(__file__).resolve().parents[1]
DAILY = ROOT / "reports" / "daily"
W_COEF = 0.25
WINDOW = 10


def _read_1min(files: list[Path], col: str) -> pd.Series:
    parts = []
    for p in files:
        if p.exists():
            s = pd.read_csv(p, parse_dates=[col]).set_index(col)
            parts.append(s.iloc[:, 0] if s.ndim == 2 else s)
    out = pd.concat(parts)
    return out[~out.index.duplicated(keep="last")].sort_index()


def load_series() -> tuple[pd.DataFrame, pd.Series, pd.Series, pd.Series]:
    """載入 1 分 K + 算 spread/Z（W10 baseline），回傳 (both, spread, z, fx)。"""
    txf = _read_1min([ROOT / "data/intraday/TXF_1min_ext.csv",
                      ROOT / "data/intraday/TXF_1min.csv"], "time")
    twn = _read_1min([ROOT / "data/sgx/twn/twn_1min_ext.csv",
                      ROOT / "data/sgx/twn/twn_1min.csv"], "ts")
    twn, _n_fake = clean_fake_ticks(twn, txf)
    fx = pd.read_csv(ROOT / "data/sgx/usdtwd_full.csv", index_col=0, parse_dates=True).iloc[:, 0]
    fx.index = fx.index.tz_localize(None).normalize()

    roll_path = ROOT / "data/sgx/twn/twn_roll_days.csv"
    if roll_path.exists():
        roll = set(pd.read_csv(roll_path, parse_dates=["date"])["date"].dt.normalize())
    else:
        fm = pd.read_csv(ROOT / "data/sgx/twn/twn_frontmonth.csv", parse_dates=["date"]).set_index("date")["front_month"]
        roll = set(fm.index[fm != fm.shift(1)].normalize())

    txf_d = txf.resample("D").last().dropna()
    twn_d = twn.resample("D").last().dropna()
    bd = pd.concat([txf_d, twn_d], axis=1, join="inner").dropna()
    bd.columns = ["txf", "twn"]
    bd = bd[~bd.index.normalize().isin(roll)]
    fxb = bd.index.normalize().map(fx.reindex(bd.index.normalize().unique(), method="ffill")).values
    spd = np.log(bd.txf.values) - np.log(bd.twn.values) - W_COEF * np.log(fxb)
    mean = pd.Series(spd, index=bd.index).rolling(WINDOW).mean().shift(1)
    std = pd.Series(spd, index=bd.index).rolling(WINDOW).std().shift(1)

    both = pd.concat([txf, twn], axis=1, join="inner").dropna()
    both.columns = ["txf", "twn"]
    both = both[~both.index.normalize().isin(roll)]
    fx1 = both.index.normalize().map(fx.reindex(both.index.normalize().unique(), method="ffill")).values
    sp1 = np.log(both.txf.values) - np.log(both.twn.values) - W_COEF * np.log(fx1)
    spread = pd.Series(sp1, index=both.index)
    z = pd.Series((sp1 - mean.reindex(both.index.normalize(), method="ffill").values)
                  / std.reindex(both.index.normalize(), method="ffill").values,
                  index=both.index)
    return both, spread, z, fx


def _rows(df: pd.Series, d: pd.Timestamp) -> pd.Series:
    return df[(df.index >= d) & (df.index < d + pd.Timedelta(days=1))]


def _ohlc(s: pd.Series) -> tuple:
    if s is None or s.empty or s.isna().all():
        return (None, None, None, None)
    return (float(s.iloc[0]), float(s.max()), float(s.min()), float(s.iloc[-1]))


def fmt(x, nd=0):
    return "-" if x is None else f"{float(x):,.{nd}f}"


def _sess(o, h, l, c, nd, kind):
    """把某時段 OHLC 格式化成有意義字串：開/收/漲跌、高低、最大|Z|。"""
    if o is None or c is None:
        return "-"
    if kind == "price":
        chg = (c - o) / o * 100 if o else 0.0
        arrow = "漲" if chg > 0.005 else ("跌" if chg < -0.005 else "平")
        return f"開{fmt(o, nd)} 收{fmt(c, nd)}（{arrow}{abs(chg):.2f}%）"
    if kind == "spread":
        return f"開{fmt(o, nd)} 收{fmt(c, nd)}（高{fmt(h, nd)}/低{fmt(l, nd)}）"
    return f"開{fmt(o, nd)} 收{fmt(c, nd)}（最大|Z|{max(abs(h), abs(l)):.2f}）"


def gen_report(day: pd.Timestamp, both: pd.DataFrame, spread: pd.Series,
               z: pd.Series, fx: pd.Series) -> str:
    """產出某一天的「市場回顧」日報 Markdown。"""
    d0 = day.normalize()
    d1 = d0 + pd.Timedelta(days=1)

    def session(mask):
        b = both[mask]
        return b.txf, b.twn, spread[mask], z[mask]

    day_mask = (both.index >= d0) & (both.index < d1) & \
               (both.index.hour * 100 + both.index.minute >= 845) & \
               (both.index.hour * 100 + both.index.minute <= 1345)
    night_mask = (both.index >= d0) & (both.index < d1 + pd.Timedelta(days=1)) & \
                 ((both.index.hour * 100 + both.index.minute >= 1500) |
                  (both.index.hour * 100 + both.index.minute < 500))
    # night_mask 會包含 d1 凌晨；只取「屬當日夜盤」的（d0 15:00 ~ d1 05:00）
    night_mask = night_mask & (both.index < d1 + pd.Timedelta(hours=5))

    txf_d, twn_d, sp_d, z_d = session(day_mask)
    txf_n, twn_n, sp_n, z_n = session(night_mask)

    weekday = "一二三四五六日"[day.weekday()]
    rows = [
        f"# 價差 Paper 日報 — {day.date()}（{weekday}）",
        "",
        "## 0. 一句話摘要",
        "⚪ 歷史補記（監控上線前，無即時訊號／無交易）",
        "",
        "## 1. 市場與價差",
        "| 項目 | 日盤 08:45–13:45 | 夜盤 15:00–05:00(跨日) |",
        "|---|---|---|",
    ]
    for label, dd, nn, nd, kind in [
        ("台指期 TXF", _ohlc(txf_d), _ohlc(txf_n), 0, "price"),
        ("富台指 TWN", _ohlc(twn_d), _ohlc(twn_n), 1, "price"),
        ("價差 spread", _ohlc(sp_d), _ohlc(sp_n), 4, "spread"),
        ("Z-score", _ohlc(z_d), _ohlc(z_n), 2, "z"),
    ]:
        rows.append(f"| {label} |{_sess(*dd, nd, kind)} |{_sess(*nn, nd, kind)} |")
    fxv = fx.reindex([d0], method="ffill")
    fx_txt = fmt(fxv.iloc[0], 3) if len(fxv) else "-"
    rows.append(f"| USD/TWD | {fx_txt} | {fx_txt} |")
    # 兩地市場收盤（夜盤優先，無夜盤取日盤）
    txf_c = _ohlc(txf_n)[3] if not txf_n.empty else _ohlc(txf_d)[3]
    twn_c = _ohlc(twn_n)[3] if not twn_n.empty else _ohlc(twn_d)[3]
    sess_name = "夜盤" if not txf_n.empty else "日盤"
    rows.append("")
    rows.append(f"**兩地收盤（{sess_name}）**：TXF {fmt(txf_c, 0)}｜TWN {fmt(twn_c, 1)}")
    rows += [
        "",
        "## 2. 訊號與交易",
        "_（歷史補記，無即時監控，無訊號／交易紀錄）_",
        "",
        "## 3. 部位與損益",
        "- 測試持倉（paper）：⚪ 空手",
        "- 真實持倉（live）：未啟用（歷史補記，無即時監控）",
        "- 累計損益：無交易紀錄",
        "",
        "## 4. 風控與執行品質",
        "_（無交易）_",
        "",
        "## 5. 資料品質",
        "_（歷史補記，由 1 分 K 重算，非即時監控）_",
        "",
        "## 6. AI 監管摘要",
        "_（無即時監控）_",
        "",
        "## 7. 待辦（給人）",
        "- 無",
        "",
    ]
    return "\n".join(rows)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--month", required=True, help="YYYY-MM")
    ap.add_argument("--overwrite", action="store_true")
    args = ap.parse_args()

    y, m = map(int, args.month.split("-"))
    both, spread, z, fx = load_series()

    days_in_month = pd.Period(f"{y}-{m:02d}").days_in_month
    made = 0
    for d in range(1, days_in_month + 1):
        day = pd.Timestamp(y, m, d)
        # 只補「有 1 分 K 資料」的日子（未來日 / 無資料日跳過）
        has_data = ((both.index >= day) & (both.index < day + pd.Timedelta(days=1))).any()
        if not has_data:
            continue
        out_dir = DAILY / f"{y}" / f"{m:02d}"
        out = out_dir / f"{day.date()}.md"
        if out.exists() and not args.overwrite:
            continue
        out_dir.mkdir(parents=True, exist_ok=True)
        md = gen_report(day, both, spread, z, fx)
        out.write_text(md, encoding="utf-8-sig")
        made += 1
    print(f"已補記 {made} 天 → reports/daily/{y}/{m:02d}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
