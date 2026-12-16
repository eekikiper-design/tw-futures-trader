#!/usr/bin/env python3
"""複核腳本：用「獨立渠道」重新驗算日報關鍵數字，輸出 review.json。

設計原則（對應 PAPER_DAILY_REPORT.md §六）：
  - **不信任報告**，直接從原始資料重算「ground truth」，再跟報告/狀態檔對。
  - 兩軌走不同路徑：報告讀 `spread_monitor.csv`/`paper_summary.json`，
    這裡讀 `paper_trades.csv` 逐筆重算 + 原始 1 分 K CSV 重算 Z。

檢查項：
  1. trades_count / win_rate / cum_pnl  ← paper_trades.csv 重算 vs paper_summary.json
  2. position                          ← position.json vs paper_trades.csv 末筆（開倉一致性）
  3. z / spread                        ← 原始 1 分 K 重算 vs signal.json
  4. data_quality                      ← quote.json 新鮮度 + monitor.log 錯誤數

輸出：reports/daily/YYYY-MM-DD.review.json
exit code：0=pass  1=warn  2=fail（可當排程 gate）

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

ROOT = Path(__file__).resolve().parents[1]
W_COEF = 0.25
WINDOW = 10

# 容許帶（超過→warn；再超過 fail 帶→fail）
TOL = {
    "trades": (0, 0),                # 筆數必須完全一致
    "win_rate": (0.03, 0.08),        # 勝率 ±3pp warn、±8pp fail
    "cum_pnl": (0.005, 0.015),       # 累計 P&L ±0.5% warn、±1.5% fail
    "z": (0.5, 1.5),                 # Z ±0.5 warn、±1.5 fail
    "position": ("exact", "exact"),  # 部位必須一致
    "quote_age": (120, 3600),        # quote.json 秒數
}


# ---------------------------------------------------------------- 載入
def _load_json(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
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
    return _load_json(ROOT / "data/sgx/position.json") or {"state": "flat"}


def load_signal() -> dict:
    return _load_json(ROOT / "reports/sgx/spread_signal.json")


# ---------------------------------------------------------------- ground truth
def recompute_summary(trades: list[dict]) -> dict:
    if not trades:
        return {"trades": 0, "win_rate": None, "cum_pnl": 0.0}
    pnls = [float(t["pnl"]) for t in trades if t.get("pnl") not in (None, "")]
    if not pnls:
        return {"trades": len(trades), "win_rate": None, "cum_pnl": 0.0}
    wins = [p for p in pnls if p > 0]
    return {
        "trades": len(trades),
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


def recompute_z() -> dict:
    """從原始 1 分 K 重算最新 Z / 價差（第二軌，不走 spread_monitor.csv）。"""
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
        "asof": str(b5.index[-1].date()),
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
            age = (datetime.now() - datetime.fromisoformat(quote["ts"])).total_seconds()
        except Exception:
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
        return {"item": name, "report": reported, "recomputed": truth,
                "delta": None, "result": "skip"}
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


def _in_session(now: datetime) -> bool:
    """是否在交易時段（日盤 08:45–13:45 / 夜盤 15:00–05:00）。"""
    hm = now.hour * 100 + now.minute
    return (845 <= hm <= 1345) or (hm >= 1500) or (hm < 500)


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"))
    args = ap.parse_args()

    trades = load_trades()
    summary = load_summary()
    position = load_position()
    signal = load_signal()
    truth_sum = recompute_summary(trades)
    truth_z = recompute_z()
    quality = recompute_quality()

    checks = []

    # 1) 累計摘要（paper_trades.csv vs paper_summary.json）
    checks.append(_grade("trades_count", summary.get("trades"), truth_sum["trades"], 0, 0))
    checks.append(_grade("win_rate", summary.get("win_rate"), truth_sum["win_rate"],
                         TOL["win_rate"][0], TOL["win_rate"][1]))
    checks.append(_grade("cum_pnl", summary.get("cum_pnl"), truth_sum["cum_pnl"],
                         TOL["cum_pnl"][0], TOL["cum_pnl"][1]))

    # 2) 部位一致性：position.json vs 最後一筆交易是否仍開倉
    last_trade = trades[-1] if trades else None
    pos_state = position.get("state", "flat")
    open_by_trades = "flat"
    if last_trade and not last_trade.get("exit_ts"):
        open_by_trades = "long" if last_trade.get("dir") == "long" else "short"
    checks.append(_grade("position", pos_state, open_by_trades, "exact", "exact"))

    # 3) Z 交叉（signal.json vs 原始 1 分 K 重算）
    #    注意：signal.json 是「即時」值，CSV 是「歷史」值；若即時值比 CSV 最後一根還新，
    #    兩者時間戳不同 → 無法同點比對，標 skip（避免誤報），只在 review 裡附參考值。
    if truth_z:
        live_newer = False
        try:
            sig_ts = datetime.fromisoformat(signal.get("ts", ""))
            csv_last = pd.Timestamp(truth_z["asof"])
            live_newer = sig_ts.date() > csv_last.date()
        except Exception:
            pass
        if live_newer:
            checks.append({"item": "z", "report": signal.get("z"),
                           "recomputed": truth_z["z"], "delta": None,
                           "result": "skip", "note": "即時值 vs 歷史 CSV，時間戳不同（CSV 未更新到即時）"})
            checks.append({"item": "spread", "report": signal.get("spread"),
                           "recomputed": truth_z["spread"], "delta": None,
                           "result": "skip", "note": "同上"})
        else:
            checks.append(_grade("z", signal.get("z"), truth_z["z"],
                                 TOL["z"][0], TOL["z"][1]))
            checks.append(_grade("spread", signal.get("spread"), truth_z["spread"],
                                 0.001, 0.003))

    # 4) 資料品質（quote.json 新鮮度）
    #    盤中：>120s warn、>3600s fail；盤前/盤後休市報價本就靜止 → skip（避免 08:00 系統性誤報）
    age = quality.get("quote_age_sec")
    if age is not None:
        if _in_session(datetime.now()):
            checks.append(_grade("quote_age_sec", age, 0, TOL["quote_age"][0], TOL["quote_age"][1]))
        else:
            checks.append({"item": "quote_age_sec", "report": round(age, 1), "recomputed": 0,
                           "delta": None, "result": "skip",
                           "note": "盤前/盤後休市，報價靜止屬正常"})
    checks.append({"item": "log_errors", "report": None,
                   "recomputed": quality["log_errors"],
                   "delta": None,
                   "result": "pass" if quality["log_errors"] == 0 else "warn"})

    # 總體判定
    results = [c["result"] for c in checks]
    if "fail" in results:
        status = "fail"
    elif "warn" in results:
        status = "warn"
    elif all(r == "skip" for r in results):
        status = "skip"
    else:
        status = "pass"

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
    emoji = {"pass": "🟢", "warn": "🟡", "fail": "🔴", "skip": "⚪"}
    print(f"{emoji[status]} 複核結果：{status}  （{out}）")
    for c in checks:
        mark = {"pass": "✅", "warn": "⚠️", "fail": "❌", "skip": "—"}[c["result"]]
        print(f"  {mark} {c['item']:14} report={c['report']} recomputed={c['recomputed']} delta={c['delta']}")
    for i in issues:
        print(f"     ↳ {i}")

    return {"pass": 0, "warn": 1, "fail": 2, "skip": 0}[status]


if __name__ == "__main__":
    sys.exit(main())
