#!/usr/bin/env python3
"""複核腳本：用「獨立渠道」重新驗算日報關鍵數字，輸出 review.json。

設計原則（對應 PAPER_DAILY_REPORT.md §六）：
  - **不信任報告**，直接從原始資料重算「ground truth」，再跟報告/狀態檔對。
  - 兩軌走不同路徑：報告讀 `spread_monitor.csv`/`paper_summary.json`，
    這裡讀 `paper_trades.csv` 逐筆重算 + 原始 1 分 K CSV 重算 Z。

檢查項：
  1. trades_count / win_rate / cum_pnl  ← paper_trades.csv 重算 vs paper_summary.json
  2. position                          ← 無 ENTRY/EXIT 事件時標 unknown
  3. z / spread                        ← 原始 K 線僅供參考，不當作同點回放
  4. data_quality                      ← quote.json 新鮮度 + monitor.log 錯誤數

輸出：reports/daily/YYYY-MM-DD.review.json
exit code：0=pass  1=warn  2=fail  3=unknown（證據不足，不放行）

用法：python scripts/verify_report.py [--date YYYY-MM-DD]
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
TAIPEI = ZoneInfo("Asia/Taipei")
W_COEF = 0.25
WINDOW = 10

# 容許帶（超過→warn；再超過 fail 帶→fail）
TOL = {
    "trades": (0, 0),                # 筆數必須完全一致
    "win_rate": (0.03, 0.08),        # 勝率 ±3pp warn、±8pp fail
    "cum_pnl": (0.005, 0.015),       # 累計 P&L ±0.5% warn、±1.5% fail
    "z": (0.5, 1.5),                 # Z ±0.5 warn、±1.5 fail
    "spread": (0.005, 0.02),         # log 價差 ±0.5% warn、±2% fail
    "position": ("exact", "exact"),  # 部位必須一致
    "quote_age": (120, 3600),        # quote.json 秒數
}


# ---------------------------------------------------------------- 載入
def _load_json(p: Path) -> dict:
    try:
        value = json.loads(p.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def load_trades() -> list[dict]:
    p = ROOT / "reports/paper/paper_trades.csv"
    if not p.exists():
        return []
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_summary() -> dict:
    return _load_json(ROOT / "reports/paper/paper_summary.json")


def load_position() -> dict:
    return _load_json(ROOT / "data/sgx/position.json")


def load_signal(date: str | None = None) -> dict:
    """報告日期的 signal（z/spread）。歷史報告（有 date）讀 spread_monitor.csv 該日末筆；
    無 date（即時檢核）讀 signal.json。2026-12-28 起：避免用「今天的 signal」去對照歷史報告。"""
    if date:
        mon = ROOT / "data/sgx/spread_monitor.csv"
        if mon.exists():
            with open(mon, encoding="utf-8") as f:
                rows = [r for r in csv.DictReader(f) if (r.get("ts") or "").startswith(date)]
            if rows:
                last = rows[-1]

                def _f(x):
                    try:
                        return float(x)
                    except (TypeError, ValueError):
                        return None
                return {"ts": last.get("ts", ""), "z": _f(last.get("z")),
                        "spread": _f(last.get("spread"))}
    return _load_json(ROOT / "reports/sgx/spread_signal.json")


# ---------------------------------------------------------------- ground truth
def recompute_summary(trades: list[dict]) -> dict:
    # 只算「已平倉」的交易（開倉事件 exit_ts 為空，2026-12-25 起存在）
    closed = [t for t in trades if t.get("exit_ts")]
    if not closed:
        return {"trades": 0, "win_rate": None, "cum_pnl": 0.0}
    pnls = [float(t["pnl"]) for t in closed if t.get("pnl") not in (None, "")]
    if not pnls:
        return {"trades": len(closed), "win_rate": None, "cum_pnl": 0.0}
    wins = [p for p in pnls if p > 0]
    return {
        "trades": len(closed),
        "win_rate": len(wins) / len(pnls),
        "cum_pnl": sum(pnls),
    }


def _read_1min(files: list[Path], col: str) -> pd.Series:
    parts = []
    for p in files:
        if p.exists():
            s = pd.read_csv(p, parse_dates=[col]).set_index(col)
            parts.append(s.iloc[:, 0] if s.ndim == 2 else s)
    if not parts:
        return pd.Series(dtype=float)
    out = pd.concat(parts)
    return out[~out.index.duplicated(keep="last")].sort_index()


def recompute_z(asof_date: str | None = None) -> dict:
    """從原始 1 分 K 重算 Z / 價差（第二軌，不走 spread_monitor.csv）。
    asof_date 給定時只取到該日 23:59，重算那天的收盤 Z（供歷史報告同日比對）。"""
    try:
        txf = _read_1min([ROOT / "data/intraday/TXF_1min_ext.csv",
                          ROOT / "data/intraday/TXF_1min.csv"], "time")
        twn = _read_1min([ROOT / "data/sgx/twn/twn_1min_ext.csv",
                          ROOT / "data/sgx/twn/twn_1min.csv"], "ts")
        fx = pd.read_csv(ROOT / "data/sgx/usdtwd_full.csv", index_col=0, parse_dates=True)
        fx = fx.iloc[:, 0].squeeze() if fx.ndim == 2 else fx.squeeze()
        fx.index = fx.index.tz_localize(None).normalize()
    except Exception:
        return {}

    # 排除凌晨盤（TWN 00:00–05:15 屬前一日夜盤）
    m = ~((twn.index.hour < 5) | ((twn.index.hour == 5) & (twn.index.minute < 15)))
    twn = twn[m]

    if asof_date:
        cutoff = pd.Timestamp(asof_date + " 23:59:59")
        txf = txf[txf.index <= cutoff]
        twn = twn[twn.index <= cutoff]

    # 換月日排除
    fm_path = ROOT / "data/sgx/twn/twn_frontmonth.csv"
    roll_days: set = set()
    if fm_path.exists():
        fm = pd.read_csv(fm_path, parse_dates=["date"]).set_index("date")["front_month"]
        roll_days = set(pd.Timestamp(d).normalize() for d in fm.index[fm != fm.shift(1)])

    # 日線 baseline（W10 rolling，shift 1）
    txf_d = txf.resample("D").last().dropna()
    twn_d = twn.resample("D").last().dropna()
    both = pd.concat([txf_d, twn_d], axis=1, join="inner").dropna()
    both.columns = ["txf", "twn"]
    both = both.drop(both.index[both.index.normalize().isin(roll_days)])
    fx_map = fx.reindex(both.index.normalize().unique(), method="ffill")
    sp_d = np.log(both.txf.values) - np.log(both.twn.values) - W_COEF * np.log(fx_map.values)
    mean = float(pd.Series(sp_d).rolling(WINDOW).mean().iloc[-1])
    std = float(pd.Series(sp_d).rolling(WINDOW).std().iloc[-1])

    # 最新 5 分 K 的 Z
    txf5 = txf.resample("5min").last().dropna()
    twn5 = twn.resample("5min").last().dropna()
    b5 = pd.concat([txf5, twn5], axis=1, join="inner").dropna()
    b5.columns = ["txf", "twn"]
    fx5 = b5.index.normalize().map(fx.reindex(b5.index.normalize().unique(), method="ffill")).values
    sp5 = np.log(b5.txf.values) - np.log(b5.twn.values) - W_COEF * np.log(fx5)
    z5 = (sp5 - mean) / std
    return {
        "asof": b5.index[-1].isoformat(),
        "spread": round(float(sp5[-1]), 5),
        "z": round(float(z5[-1]), 3),
        "txf": round(float(b5.txf.iloc[-1]), 1),
        "twn": round(float(b5.twn.iloc[-1]), 1),
    }


def recompute_quality() -> dict:
    """quote.json 新鮮度 + monitor.log 錯誤數（第二軌，不走 signal.json）。"""
    quote = _load_json(ROOT / ".." / "spf-twn" / "quote.json")
    age = None
    if quote.get("ts"):
        try:
            ts = datetime.fromisoformat(quote["ts"])
            age = (datetime.now(TAIPEI) - (ts if ts.tzinfo else ts.replace(tzinfo=TAIPEI))).total_seconds()
        except (TypeError, ValueError):
            pass
    errs = 0
    log = ROOT / "data/sgx/monitor.log"
    if log.exists():
        try:
            text = log.read_text(encoding="utf-8", errors="replace")
            errs = len(re.findall(r"(ERROR|Traceback|失敗|錯誤|Exception)", text))
        except Exception:
            pass
    return {"quote_age_sec": age, "log_errors": errs}


# ---------------------------------------------------------------- 比對
def _grade(name: str, reported, truth, warn_band, fail_band, higher_better=True) -> dict:
    if reported is None or truth is None:
        return _unknown(name, reported, truth, "缺少可比對的值")
    if isinstance(reported, str) or isinstance(truth, str):
        ok = str(reported).strip() == str(truth).strip()
        return {"item": name, "report": reported, "recomputed": truth,
                "delta": 0 if ok else 1, "result": "pass" if ok else "fail"}
    delta = abs(float(reported) - float(truth))
    if delta <= warn_band:
        result = "pass"
    elif delta <= fail_band:
        result = "warn"
    else:
        result = "fail"
    return {"item": name, "report": reported, "recomputed": truth,
                "delta": round(delta, 6), "result": result}


def _unknown(name: str, reported, truth, reason: str) -> dict:
    return {"item": name, "report": reported, "recomputed": truth,
            "delta": None, "result": "unknown", "note": reason}


def _replay_checks(position: dict, signal: dict, reference: dict, trades: list[dict]) -> list[dict]:
    checks: list[dict] = []

    # position：paper_trades.csv 的開倉事件（exit_ts 空）vs position.json
    open_entries = [t for t in trades if t.get("entry_ts") and not t.get("exit_ts")]
    reported_state = position.get("state")
    if open_entries:
        last_open = max(open_entries, key=lambda t: t["entry_ts"])
        recomputed = f"open:{last_open['dir']}"
        ok = reported_state == last_open["dir"]
        checks.append({
            "item": "position", "report": reported_state, "recomputed": recomputed,
            "delta": 0 if ok else 1, "result": "pass" if ok else "fail",
            "note": f"開倉事件 {last_open['entry_ts']} dir={last_open['dir']}"
                   f"（{'一致' if ok else '與 position.json 不一致'}）",
        })
    elif reported_state in ("flat", None):
        checks.append({"item": "position", "report": reported_state, "recomputed": "flat",
                       "delta": 0, "result": "pass",
                       "note": "無開倉事件且 position.json 為 flat"})
    else:
        checks.append(_unknown("position", reported_state, None,
                               f"無開倉事件紀錄（paper_trades.csv 缺 entry）"))

    # spread / z：第二軌（1 分 K 重算）asof 與 signal ts 同一天才比對
    signal_day = (signal.get("ts") or "")[:10]
    ref_day = (reference.get("asof") or "")[:10]
    same_day = bool(ref_day) and ref_day == signal_day
    rep_sp, ref_sp = signal.get("spread"), reference.get("spread")
    # z 的語意要跟 monitor 一致：用「進場時錨定的 baseline」（position.json entry.baseline），
    # 而不是滾動 W10——否則換月把 std 撐大、z 被壓低（2026-12-28 對齊）。
    entry = position.get("entry") or {}
    eb = entry.get("baseline") or {}
    ref_z = None
    if ref_sp is not None and eb.get("mean") is not None and eb.get("std") is not None:
        try:
            ref_z = (float(ref_sp) - float(eb["mean"])) / float(eb["std"])
        except (TypeError, ValueError, ZeroDivisionError):
            ref_z = None
    if ref_z is None:
        ref_z = reference.get("z")

    for name, rep, ref in (("spread", rep_sp, ref_sp), ("z", signal.get("z"), ref_z)):
        if rep is None or ref is None:
            checks.append(_unknown(name, rep, ref, "signal 或第二軌無值"))
        elif same_day:
            checks.append(_grade(name, rep, ref, TOL[name][0], TOL[name][1]))
        else:
            checks.append(_unknown(name, rep, ref,
                                   f"第二軌 asof={ref_day or '?'} 與 signal {signal_day or '?'} 不同日"
                                   f"（1 分 K 停更或時區差異）"))
    return checks


def _overall_status(checks: list[dict]) -> str:
    results = {c["result"] for c in checks}
    for status in ("fail", "unknown", "warn", "pass"):
        if status in results:
            return status
    return "unknown"


def _load_trading_days() -> set:
    """TAIFEX×SGX 交集交易日（data/market_trading_dates.csv，單欄 date）。"""
    p = ROOT / "data/market_trading_dates.csv"
    days: set = set()
    if p.exists():
        with open(p, encoding="utf-8") as f:
            next(f, None)
            days = {line.strip() for line in f if line.strip()}
    return days


def _in_session(now: datetime) -> bool:
    """是否在交易時段：今天必須是交易日（曆），且時鐘在日盤 08:45–13:45 / 夜盤 15:00–05:00。
    2026-12-26 起加曆判斷：週末/假日報價靜止不再誤報（只看時鐘會把週六當交易時段）。"""
    if now.strftime("%Y-%m-%d") not in _load_trading_days():
        return False
    hm = now.hour * 100 + now.minute
    return (845 <= hm <= 1345) or (hm >= 1500) or (hm < 500)


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=datetime.now(TAIPEI).strftime("%Y-%m-%d"))
    args = ap.parse_args()

    trades = load_trades()
    summary = load_summary()
    position = load_position()
    signal = load_signal(args.date)
    truth_sum = recompute_summary(trades)
    try:
        truth_z = recompute_z(args.date)
    except (IndexError, KeyError, TypeError, ValueError):
        truth_z = {}
    quality = recompute_quality()

    checks = []

    # 1) 累計摘要（paper_trades.csv vs paper_summary.json）
    checks.append(_grade("trades_count", summary.get("trades"), truth_sum["trades"], 0, 0))
    checks.append(_grade("win_rate", summary.get("win_rate"), truth_sum["win_rate"],
                         TOL["win_rate"][0], TOL["win_rate"][1]))
    checks.append(_grade("cum_pnl", summary.get("cum_pnl"), truth_sum["cum_pnl"],
                         TOL["cum_pnl"][0], TOL["cum_pnl"][1]))

    # 2–3) 部位由開倉事件獨立核對；z/spread 同日才比對（2026-12-25 起）
    checks.extend(_replay_checks(position, signal, truth_z, trades))

    # 4) 資料品質（quote.json 新鮮度）
    #    盤中：>120s warn、>3600s fail；盤前/盤後休市報價本就靜止 → skip（避免 08:00 系統性誤報）
    age = quality.get("quote_age_sec")
    if age is not None:
        if age < 0:
            checks.append({"item": "quote_age_sec", "report": age, "recomputed": 0,
                           "delta": None, "result": "fail", "note": "報價時間在未來"})
        elif _in_session(datetime.now(TAIPEI)):
            checks.append(_grade("quote_age_sec", age, 0, TOL["quote_age"][0], TOL["quote_age"][1]))
        else:
            checks.append({"item": "quote_age_sec", "report": round(age, 1), "recomputed": 0,
                           "delta": None, "result": "skip",
                           "note": "盤前/盤後休市，報價靜止屬正常"})
    checks.append({"item": "log_errors", "report": None,
                   "recomputed": quality["log_errors"],
                   "delta": None,
                   "result": "pass" if quality["log_errors"] == 0 else "warn"})

    status = _overall_status(checks)

    issues = [f"{c['item']}: report={c['report']} recomputed={c['recomputed']} delta={c['delta']}"
              for c in checks if c["result"] in ("warn", "fail")]

    review = {
        "date": args.date,
        "status": status,
        "checks": checks,
        "issues": issues,
        "recomputed": {"summary": truth_sum, "z": truth_z, "quality": quality},
    }

    # 結構化存放：reports/daily/YYYY/MM/YYYY-MM-DD.review.json
    out_dir = ROOT / "reports/daily" / args.date[:4] / args.date[5:7]
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{args.date}.review.json"
    out.write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8")

    # 印出人類可讀結果
    emoji = {"pass": "🟢", "warn": "🟡", "fail": "🔴", "unknown": "⚪"}
    print(f"{emoji[status]} 複核結果：{status}  （{out}）")
    for c in checks:
        mark = {"pass": "✅", "warn": "⚠️", "fail": "❌", "skip": "—", "unknown": "?"}[c["result"]]
        print(f"  {mark} {c['item']:14} report={c['report']} recomputed={c['recomputed']} delta={c['delta']}")
        if c.get("note"):
            print(f"     ↳ {c['note']}")
    for i in issues:
        print(f"     ↳ {i}")

    return {"pass": 0, "warn": 1, "fail": 2, "unknown": 3}[status]


if __name__ == "__main__":
    sys.exit(main())
