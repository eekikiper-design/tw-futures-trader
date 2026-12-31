#!/usr/bin/env python3
"""每日報告產生器（第一軌）——依 PAPER_DAILY_REPORT.md §二 產出七段日報。

讀取：
  - data/sgx/spread_monitor.csv   （每分鐘流水 → §1 市場價差、§2 訊號、§6 告警）
  - reports/paper/paper_trades.csv / paper_summary.json（→ §2 交易、§3 部位損益）
  - data/sgx/position.json        （→ §3 部位）
  - reports/sgx/spread_signal.json（→ §5 資料品質、§0 摘要）
  - spf-twn/quote.json + monitor.log（→ §5 資料品質，獨立渠道）

輸出：reports/daily/YYYY-MM-DD.md（供人掃一眼 + 供 verify_report.py 複核）

用法：python scripts/daily_report.py [--date YYYY-MM-DD]
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SPF = ROOT.parent / "spf-twn"  # MDC 橋接（workspace，非 repo）


# ---------------------------------------------------------------- 載入
def _load_json(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def load_monitor() -> pd.DataFrame:
    p = ROOT / "data/sgx/spread_monitor.csv"
    if not p.exists():
        return pd.DataFrame()
    try:
        df = pd.read_csv(p, parse_dates=["ts"])
        return df.dropna(subset=["ts"])
    except Exception:
        return pd.DataFrame()


def load_trades() -> list[dict]:
    p = ROOT / "reports/paper/paper_trades.csv"
    if not p.exists():
        return []
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------- 工具
def fmt(x, nd=0) -> str:
    try:
        return f"{float(x):,.{nd}f}"
    except (TypeError, ValueError):
        return str(x)


def sess_rows(df: pd.DataFrame, day: pd.Timestamp) -> dict[str, pd.DataFrame]:
    """把 monitor 流水按「日盤 / 夜盤」切開（夜盤跨日 d0 15:00 → d1 05:00）。"""
    d0 = day.normalize()
    d1 = d0 + pd.Timedelta(days=1)
    # 日盤：d0 08:45–13:45
    day_mask = (df["ts"] >= d0) & (df["ts"] < d1) & \
               (df["ts"].dt.hour * 100 + df["ts"].dt.minute >= 845) & \
               (df["ts"].dt.hour * 100 + df["ts"].dt.minute <= 1345)
    # 夜盤：d0 15:00 → d1 05:00（跨午夜，含隔日 00:00–05:00）
    night_mask = (df["ts"] >= d0 + pd.Timedelta(hours=15)) & \
                 (df["ts"] < d1 + pd.Timedelta(hours=5))
    return {"day": df[day_mask], "night": df[night_mask]}


def ohlc(s: pd.Series) -> tuple:
    """回傳 (開, 高, 低, 收) 原始 float；空則全 None（由呼叫端格式化）。"""
    if s is None or s.empty or s.isna().all():
        return (None, None, None, None)
    return (float(s.iloc[0]), float(s.max()), float(s.min()), float(s.iloc[-1]))


def _sess(vals, nd: int, kind: str) -> str:
    """把某時段 (開,高,低,收) 格式化成有意義字串：開/收/漲跌、高低、最大|Z|。"""
    o, h, l, c = vals
    if o is None or c is None:
        return "-"
    if kind == "price":
        chg = (c - o) / o * 100 if o else 0.0
        arrow = "漲" if chg > 0.005 else ("跌" if chg < -0.005 else "平")
        return f"開{fmt(o, nd)} 收{fmt(c, nd)}（{arrow}{abs(chg):.2f}%）"
    if kind == "spread":
        return f"開{fmt(o, nd)} 收{fmt(c, nd)}（高{fmt(h, nd)}/低{fmt(l, nd)}）"
    return f"開{fmt(o, nd)} 收{fmt(c, nd)}（最大|Z|{max(abs(h), abs(l)):.2f}）"


def _sig_count(monitor: pd.DataFrame) -> int:
    """進場訊號筆數（signal 欄非空）。"""
    if monitor.empty or "signal" not in monitor.columns:
        return 0
    s = monitor["signal"].astype("string").fillna("")
    return int((s.str.len() > 0).sum())


def _pre_count(monitor: pd.DataFrame) -> int:
    """接近門檻次數（pre_alert 欄，相容 bool/字串）。"""
    if monitor.empty or "pre_alert" not in monitor.columns:
        return 0
    p = monitor["pre_alert"].map(lambda x: str(x).strip().lower() in ("true", "1", "yes"))
    return int(p.sum())


# ---------------------------------------------------------------- 各段
def section_0(signal: dict, monitor: pd.DataFrame, summary: dict,
              quality: dict) -> str:
    z = signal.get("z")
    pos = signal.get("position", "flat")
    # 狀態燈（log 錯誤 與 報價停滯 分開；報價停滯只在交易時段才亮燈，盤前/盤後休市屬正常）
    age = quality.get("quote_age_sec")
    errs = quality.get("log_errors", 0)
    hm = datetime.now().hour * 100 + datetime.now().minute
    in_session = (845 <= hm <= 1345) or (hm >= 1500) or (hm < 500)
    if errs > 0:
        light, why = "🔴", "monitor.log 有錯誤"
    elif in_session and age is not None and age > 3600:
        light, why = "🔴", "報價停滯>60 分"
    elif (in_session and age is not None and age > 120) or signal.get("pre_alert"):
        light, why = "🟡", "報價停滯>2 分 或 接近門檻"
    else:
        light, why = "🟢", "正常"
    n_sig = _sig_count(monitor)
    cum = summary.get("cum_pnl")
    cum_txt = f"{float(cum)*100:+.2f}%" if cum is not None else "-"
    z_txt = f"{z:+.2f}" if z is not None else "-"
    pos_txt = {"long": "🟢 做多", "short": "🔴 做空", "flat": "⚪ 空手"}.get(pos, pos)
    return (f"{light} {why}｜{pos_txt}｜Z={z_txt}｜當日訊號 {n_sig} 筆｜"
            f"累計 P&L {cum_txt}")


def section_1(monitor: pd.DataFrame, day: pd.Timestamp, signal: dict) -> str:
    if monitor.empty:
        return "_（今日無監控資料）_"
    parts = sess_rows(monitor, day)
    lines = ["| 項目 | 日盤 08:45–13:45 | 夜盤 15:00–05:00(跨日) |", "|---|---|---|"]
    for label, col, nd, kind in [("台指期 TXF", "txf_mid", 0, "price"),
                                 ("富台指 TWN", "twn_price", 1, "price"),
                                 ("價差 spread", "spread", 4, "spread"),
                                 ("Z-score", "z", 2, "z")]:
        d = ohlc(parts["day"].get(col)) if col in parts["day"].columns else (None, None, None, None)
        n = ohlc(parts["night"].get(col)) if col in parts["night"].columns else (None, None, None, None)
        lines.append(f"| {label} |{_sess(d, nd, kind)} |{_sess(n, nd, kind)} |")
    fx = signal.get("usdtwd")
    lines.append(f"| USD/TWD | {fmt(fx, 3) if fx else '-'} | {fmt(fx, 3) if fx else '-'} |")
    # 兩地市場收盤（夜盤優先，無夜盤取日盤）
    txf_c = parts["night"]["txf_mid"].iloc[-1] if "txf_mid" in parts["night"].columns and len(parts["night"]) else \
            (parts["day"]["txf_mid"].iloc[-1] if "txf_mid" in parts["day"].columns and len(parts["day"]) else None)
    twn_c = parts["night"]["twn_price"].iloc[-1] if "twn_price" in parts["night"].columns and len(parts["night"]) else \
            (parts["day"]["twn_price"].iloc[-1] if "twn_price" in parts["day"].columns and len(parts["day"]) else None)
    sess_name = "夜盤" if "txf_mid" in parts["night"].columns and len(parts["night"]) else "日盤"
    lines.append("")
    lines.append(f"**兩地收盤（{sess_name}）**：TXF {fmt(txf_c, 0)}｜TWN {fmt(twn_c, 1)}")
    return "\n".join(lines)


def section_2(monitor: pd.DataFrame, trades: list[dict]) -> str:
    lines = []
    if not monitor.empty:
        lines.append(f"- 訊號觸發：進場 {_sig_count(monitor)} 次、接近門檻 {_pre_count(monitor)} 次")
    else:
        lines.append("- 訊號觸發：無")
    lines.append("")
    if not trades:
        lines.append("_（尚無 paper 交易）_")
        return "\n".join(lines)
    lines.append("| # | 進場 | 出場 | 方向 | 進場Z | 出場Z | P&L | 原因 |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for i, t in enumerate(trades, 1):
        lines.append(f"| {i} | {t.get('entry_ts','')} | {t.get('exit_ts','-')} | "
                     f"{t.get('dir','')} | {t.get('entry_z','')} | {t.get('exit_z','-')} | "
                     f"{fmt(t.get('pnl'),4)} | {t.get('reason','')} |")
    return "\n".join(lines)


def _live_txt() -> str:
    """讀 live_hedge_journal.json，回傳實盤對沖狀態（取代硬編「未啟用」）。"""
    j = _load_json(ROOT / "reports/paper/live_hedge_journal.json")
    if not j:
        return "未啟用（無實盤對沖紀錄）"
    st = j.get("status", "?")
    if st == "open":
        d = j.get("direction", "")
        ez = (j.get("entry") or {}).get("z")
        return f"🔴 持倉中（{d}，進場 Z={ez}）" if ez is not None else f"🔴 持倉中（{d}）"
    if st == "closed":
        ex = j.get("exit") or {}
        pnl = ex.get("pnl_est_ntd")
        if isinstance(pnl, (int, float)):
            sign = "+" if pnl >= 0 else "-"
            pnl_s = f"，約 {sign}NT${abs(pnl)/10000:.1f}萬"
        else:
            pnl_s = ""
        return f"⚪ 已平倉（{ex.get('reason', '')}{pnl_s}）"
    return f"狀態：{st}"


def section_3(position: dict, summary: dict, trades: list[dict]) -> str:
    pos = position.get("state", "flat")
    pos_txt = {"long": "🟢 做多價差（買台指期、賣富台指）",
               "short": "🔴 做空價差（賣台指期、買富台指）",
               "flat": "⚪ 空手"}.get(pos, pos)
    lines = [f"- 測試持倉（paper）：{pos_txt}"]
    if pos != "flat" and position.get("entry"):
        e = position["entry"]
        lines.append(f"  - 進場：價差 {e.get('spread','-')}、Z={e.get('z','-')}、{e.get('ts','-')}")
    lines.append(f"- 真實持倉（live）：{_live_txt()}")
    lines.append("")
    cum = summary.get("cum_pnl")
    wr = summary.get("win_rate")
    mdd = summary.get("max_drawdown")
    lines.append(f"- 累計：{summary.get('trades', len(trades))} 筆｜勝率 "
                 f"{fmt(float(wr)*100, 1) if wr is not None else '-'}%｜"
                 f"累計 P&L {fmt(float(cum)*100, 2) if cum is not None else '-'}%｜"
                 f"MDD {fmt(float(mdd)*100, 2) if mdd is not None else '-'}%")
    return "\n".join(lines)


def section_4(trades: list[dict]) -> str:
    if not trades:
        return "_（尚無交易，無執行品質可評）_"
    pnls = [float(t["pnl"]) for t in trades if t.get("pnl") not in (None, "")]
    wins = sum(1 for p in pnls if p > 0)
    stops = sum(1 for t in trades if "停損" in (t.get("reason") or "") or "stop" in (t.get("reason") or "").lower())
    lines = [
        f"- 交易 {len(trades)} 筆｜勝 {wins} 負 {len(pnls)-wins}｜停損觸發 {stops} 筆",
        "- supervise_spread.py 每小時跑（方向/平倉/停損頻率），異常會 exit 1 並告警",
    ]
    return "\n".join(lines)


def section_5(signal: dict, quality: dict) -> str:
    src = signal.get("twn_source", "-")
    src_txt = "MDC 即時" if src == "mdc" else ("yfinance 回退(⚠️)" if src else "-")
    age = quality.get("quote_age_sec")
    age_txt = f"{age:.0f}s" if age is not None else "-"
    lines = [
        f"- 富台指來源：{src_txt}｜quote.json 年齡 {age_txt}",
        f"- Shioaji 台指期：{'✅' if signal.get('txf_mid') else '❌'}｜心跳 {signal.get('heartbeat', '-')}",
        f"- monitor.log 錯誤數：{quality.get('log_errors', 0)}",
    ]
    return "\n".join(lines)


def section_6(monitor: pd.DataFrame) -> str:
    if monitor.empty:
        return "_（無監看事件）_"
    return f"- 接近門檻 {_pre_count(monitor)} 次｜進場訊號 {_sig_count(monitor)} 次（明細見 §2）"


def section_7(quality: dict, signal: dict) -> str:
    items = []
    age = quality.get("quote_age_sec")
    hm = datetime.now().hour * 100 + datetime.now().minute
    in_session = (845 <= hm <= 1345) or (hm >= 1500) or (hm < 500)
    if in_session and age is not None and age > 120:
        items.append("- [ ] 富台指報價停滯 >2 分，確認 MDC 橋接是否在跑（`run_monitor.cmd`）")
    if signal.get("twn_source") and signal.get("twn_source") != "mdc":
        items.append("- [ ] 富台指回退 yfinance，檢查 MDC 連線")
    if quality.get("log_errors", 0) > 0:
        items.append("- [ ] monitor.log 有錯誤，檢視並修正")
    if not items:
        items.append("- 無（一切正常）")
    return "\n".join(items)


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"))
    args = ap.parse_args()
    day = pd.Timestamp(args.date)

    monitor = load_monitor()
    trades = load_trades()
    summary = _load_json(ROOT / "reports/paper/paper_summary.json")
    position = _load_json(ROOT / "data/sgx/position.json") or {"state": "flat"}
    signal = _load_json(ROOT / "reports/sgx/spread_signal.json")

    quote = _load_json(SPF / "quote.json")
    quote_age = None
    if quote.get("ts"):
        try:
            quote_age = (datetime.now() - datetime.fromisoformat(quote["ts"])).total_seconds()
        except Exception:
            pass
    log_errs = 0
    log = ROOT / "data/sgx/monitor.log"
    if log.exists():
        try:
            log_errs = len(re.findall(r"(ERROR|Traceback|失敗|錯誤|Exception)", log.read_text(encoding="utf-8", errors="replace")))
        except Exception:
            pass
    quality = {"quote_age_sec": quote_age, "log_errors": log_errs}

    weekday = "一二三四五六日"[day.weekday()]
    md = "\n".join([
        f"# 價差 Paper 日報 — {args.date}（{weekday}）",
        "",
        "## 0. 一句話摘要",
        section_0(signal, monitor, summary, quality),
        "> 註：§0 的 Z 為 signal.json 即時值；§1 的 Z 為該時段 OHLC（時間窗不同）。",
        "",
        "## 1. 市場與價差",
        section_1(monitor, day, signal),
        "",
        "## 2. 訊號與交易",
        section_2(monitor, trades),
        "",
        "## 3. 部位與損益",
        section_3(position, summary, trades),
        "",
        "## 4. 風控與執行品質",
        section_4(trades),
        "",
        "## 5. 資料品質",
        section_5(signal, quality),
        "",
        "## 6. AI 監管摘要",
        section_6(monitor),
        "",
        "## 7. 待辦（給人）",
        section_7(quality, signal),
        "",
        "---",
        f"_即時監控：`reports/sgx/txf_vs_twn_live.html`｜複核：`reports/daily/{args.date}.review.json`_",
    ])

    # 結構化存放：reports/daily/YYYY/MM/YYYY-MM-DD.md（逐日逐月逐年）
    out_dir = ROOT / "reports/daily" / f"{day.year}" / f"{day.month:02d}"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{args.date}.md"
    # The static report server serves .md without a charset; the BOM identifies UTF-8.
    out.write_text(md, encoding="utf-8-sig")
    print(f"已產生 {out}")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
