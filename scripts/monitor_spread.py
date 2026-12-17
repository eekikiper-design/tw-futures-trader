#!/usr/bin/env python3
"""台指期(TXF) vs 富台指(TWN) 價差即時監控 + 訊號 + 倉位管理 + 通知（PAPER，不下單）。

資料源：
  - 台指期 TXF 夜盤：Shioaji 即時 bid/ask（近月）
  - 富台指 TWN：yfinance 1 分鐘輪詢（近月 TWN-Z26.SI 等）
  - 匯率 USD/TWD：yfinance

訊號（5 分鐘級回測驗證，2026-12 定案）：Z-score，進場 |Z|>2.0、出場 = 進場 Z±1.5（錨定）、-3% 停損、10 日窗

倉位管理（持久化，一筆一筆做，平倉後才能再進）：
  data/sgx/position.json = {"state":"flat|long|short","entry":{...},"ts":...}

輸出：
  data/sgx/spread_monitor.csv（每分鐘流水）
  reports/sgx/spread_signal.json（最新狀態 + 心跳，供 agent/watchdog 讀）
  進出場時：Telegram 通知「你」＋寫 signal.json 通知「我(agent)」

用法：
  python scripts/monitor_spread.py --once          # 抓一次
  python scripts/monitor_spread.py --minutes 840   # 夜盤監控（15:00~05:00）
  python scripts/monitor_spread.py --daemon        # 常駐（自行判斷監控時段，launchd KeepAlive）
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
from dotenv import load_dotenv

sys.path.insert(0, str(Path("src").resolve()))
from tw_futures.data.calendar import load_trading_dates  # noqa: E402
from tw_futures.data.fx import load_fx_daily  # noqa: E402
from tw_futures.data.session import in_monitor_window  # noqa: E402
from tw_futures.monitor import compute_spread, decide_signal, make_quote_source  # noqa: E402

OUT_CSV = Path("data/sgx/spread_monitor.csv")
OUT_JSON = Path("reports/sgx/spread_signal.json")
POSITION = Path("data/sgx/position.json")
TRADES = Path("reports/paper/paper_trades.csv")
SUMMARY = Path("reports/paper/paper_summary.json")
TXF_NOTIONAL = 9_000_000  # 台指期 1 口名目（台股 45000 × 200），供台幣 P&L 換算
MARGIN_TWD = 1_300_000    # 1 組價差原始保證金（TXF 40 萬 + 18×MTWN 5 萬，見 config/spread.yaml margin）

ENTRY_Z = 2.0          # 盤中進場門檻（追求高報酬：全期 CAGR +10.4%/年、夏普 2.02；OOS +5256bp、年化 24.2%、MDD -3.22%）
EXIT_REVERSION = 1.5   # 出場 = 進場 Z ± 1.5（錨定實際進場 Z，非固定水位）
PRE_ALERT_Z = 1.6      # 接近門檻通知：|Z| > ENTRY_Z×0.8 → 通知 AI 開始盯執行
STOP_PCT = 0.03        # live 安全網：-3% 日內硬停損（寬到平常不觸發，只防結構性斷裂）
WINDOW = 10
W_COEF = 0.25     # 匯率加權係數（s(w) = ln(TXF) − ln(TWN) − w×ln(FX)）


def load_position() -> dict:
    if POSITION.exists():
        try:
            return json.loads(POSITION.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"state": "flat", "entry": None, "ts": None}


def save_position(pos: dict):
    POSITION.parent.mkdir(parents=True, exist_ok=True)
    POSITION.write_text(json.dumps(pos, ensure_ascii=False, indent=2), encoding="utf-8")


def append_trade(entry_ts: str, exit_ts: str, direction: str, entry_spread: float,
                 exit_spread: float, entry_z, exit_z, entry_txf, entry_twn,
                 exit_txf, exit_twn, pnl: float, reason: str) -> None:
    """事件驅動：出場時直接把「完整交易」append 到 paper_trades.csv。

    口數固定「最小單位」1 TXF : 18 MTWN；記錄雙腿進/出場價，供對帳與報告。
    """
    import csv
    fields = ["entry_ts", "exit_ts", "dir", "txf_qty", "mtwn_qty",
              "entry_spread", "exit_spread", "entry_z", "exit_z",
              "entry_txf", "entry_twn", "exit_txf", "exit_twn",
              "pnl", "pnl_twd", "reason"]
    TRADES.parent.mkdir(parents=True, exist_ok=True)
    first = not TRADES.exists()
    with open(TRADES, "a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if first:
            w.writerow(fields)
        w.writerow([entry_ts, exit_ts, direction, 1, 18,
                    f"{entry_spread:.5f}", f"{exit_spread:.5f}", f"{entry_z}", f"{exit_z}",
                    f"{entry_txf:.1f}", f"{entry_twn:.1f}", f"{exit_txf:.1f}", f"{exit_twn:.1f}",
                    f"{pnl:.5f}", f"{pnl * TXF_NOTIONAL:.0f}", reason])


def update_paper_summary() -> None:
    """出場後重算 paper_summary.json（筆數/勝率/累計 P&L/MDD，供日報與複核讀）。"""
    import csv
    if not TRADES.exists():
        return
    with open(TRADES, encoding="utf-8") as f:
        trades = list(csv.DictReader(f))
    if not trades:
        return
    pnls = [float(t["pnl"]) for t in trades if t.get("pnl") not in (None, "")]
    pnls_twd = [float(t["pnl_twd"]) for t in trades if t.get("pnl_twd") not in (None, "")]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p <= 0]
    cum = np.cumsum(pnls) if pnls else []
    peak = np.maximum.accumulate(cum) if len(cum) else []
    dd = cum - peak if len(cum) else []
    summary = {
        "asof": datetime.now().isoformat(timespec="seconds"),
        "trades": len(trades),
        "win_rate": (len(wins) / len(pnls)) if pnls else None,
        "avg_win": (sum(wins) / len(wins)) if wins else 0.0,
        "avg_loss": (sum(losses) / len(losses)) if losses else 0.0,
        "cum_pnl": round(sum(pnls), 5) if pnls else 0.0,
        "cum_pnl_twd": round(sum(pnls_twd), 0) if pnls_twd else 0.0,
        "max_drawdown": round(float(dd.min()), 5) if len(dd) else 0.0,
    }
    SUMMARY.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")


def send_telegram(text: str) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        return False
    try:
        import urllib.parse
        import urllib.request
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        data = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode()
        with urllib.request.urlopen(url, data=data, timeout=10):
            return True
    except Exception:
        return False


def load_baseline() -> dict:
    """六年 baseline（2021-2023 ext + 2024-2026 current），排除凌晨盤 + 換月日。"""
    # 台指期：六年
    txf = pd.concat([
        pd.read_csv("data/intraday/TXF_1min_ext.csv", parse_dates=["time"]).set_index("time")["close"],
        pd.read_csv("data/intraday/TXF_1min.csv", parse_dates=["time"]).set_index("time")["close"],
    ])
    txf = txf[~txf.index.duplicated(keep="last")].sort_index()
    # 富台指：六年，排除凌晨盤（00:00-05:15）
    twn = pd.concat([
        pd.read_csv("data/sgx/twn/twn_1min_ext.csv", parse_dates=["ts"]).set_index("ts")["close"],
        pd.read_csv("data/sgx/twn/twn_1min.csv", parse_dates=["ts"]).set_index("ts")["close"],
    ])
    twn = twn[~twn.index.duplicated(keep="last")].sort_index()
    m = ~((twn.index.hour < 5) | ((twn.index.hour == 5) & (twn.index.minute < 15)))
    twn = twn[m]

    fx = load_fx_daily()
    txf_d = txf.resample("D").last().dropna()
    twn_d = twn.resample("D").last().dropna()
    both = pd.concat([txf_d, twn_d], axis=1, join="inner").dropna()
    both.columns = ["txf", "twn"]
    # 排除換月日（TWN 接縫）
    fm = pd.read_csv("data/sgx/twn/twn_frontmonth.csv", parse_dates=["date"]).set_index("date")["front_month"]
    roll_days = set(pd.Timestamp(d).normalize() for d in fm.index[fm != fm.shift(1)])
    both = both.drop(both.index[both.index.normalize().isin(roll_days)])

    fx_map = fx.reindex(both.index.normalize().unique(), method="ffill")
    fx_hist = both.index.normalize().map(fx_map).values
    spread = np.log(both.txf) - np.log(both.twn) - W_COEF * np.log(fx_hist)
    return {
        "asof": str(both.index[-1].date()),
        "mean": float(spread.rolling(WINDOW).mean().iloc[-1]),
        "std": float(spread.rolling(WINDOW).std().iloc[-1]),
    }


def load_day_closes():
    """載入台指期與富台指「最近日盤收盤價」，供夜盤估算富台指用。

    yfinance 的富台指「只有日盤（到 13:50）」，夜盤會凍結 → 用
    「富台指日盤收盤 × (台指期現價 / 台指期日盤收盤)」估算富台指夜盤價。
    """
    try:
        txf = pd.read_csv("data/intraday/TXF_1min.csv", parse_dates=["time"]).set_index("time")["close"]
        twn = pd.read_csv("data/sgx/twn/twn_1min.csv", parse_dates=["ts"]).set_index("ts")["close"]
    except Exception:
        return None, None
    txf_day = txf[(txf.index.hour >= 8) & (txf.index.hour < 14)]
    twn_day = twn[(twn.index.hour >= 8) & (twn.index.hour < 14)]
    # 對齊：TXF（每日更新）與 TWN（SGX tick 隔日才出）日期可能不同，
    # 取「兩者都有日盤資料」的最近一天，避免基準錯配算出假價差。
    common = set(txf_day.index.normalize()) & set(twn_day.index.normalize())
    if not common:
        return None, None
    last_day = max(common)
    txf_close = float(txf_day[txf_day.index.normalize() == last_day].iloc[-1])
    twn_close = float(twn_day[twn_day.index.normalize() == last_day].iloc[-1])
    return txf_close, twn_close


# 交易時段判斷已抽到 src/tw_futures/data/session.py（in_monitor_window）共用，
# 與 watchdog_spread.py 引用同一份，避免兩邊漂移。


def touch_heartbeat(now: str) -> None:
    """只更新 signal.json 的 ts/heartbeat，代表監控進程活著；保留其餘狀態。"""
    try:
        res = json.loads(OUT_JSON.read_text(encoding="utf-8")) if OUT_JSON.exists() else {}
    except Exception:
        res = {}
    res["ts"] = now
    res["heartbeat"] = now
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--minutes", type=int, default=0)
    ap.add_argument("--daemon", action="store_true", help="常駐：自行判斷監控時段，休市休眠")
    args = ap.parse_args()
    load_dotenv(".env")  # 先載入 .env（FINMIND_TOKEN / SJ_*），供下方抓取/登入使用
    trading_days = load_trading_dates()  # 交易日曆（空 set → 只排除週末）

    baseline = load_baseline()
    print(f"baseline: asof={baseline['asof']} mean={baseline['mean']:.4f} std={baseline['std']:.4f}")

    txf_day_close, twn_day_close = load_day_closes()
    print(f"日盤收盤基準：TXF={txf_day_close} TWN={twn_day_close}（夜盤估算富台指用）")

    quote_source = make_quote_source("shioaji")
    quote_source.start()
    print("TXF 報價源已啟動（永豐 Shioaji + MDC + FinMind FX）")

    pos = load_position()
    print(f"目前倉位：{pos['state']}")

    pre_alert = {"armed": True}  # 接近門檻通知的一次性開關

    def step():
        quote = quote_source.fetch()
        fx_now = quote.fx_usdtwd
        bid = quote.txf_bid
        ask = quote.txf_ask
        now_dt = datetime.now()
        now = now_dt.isoformat(timespec="seconds")
        is_night = now_dt.hour >= 15 or now_dt.hour < 5
        if not bid or not fx_now:
            touch_heartbeat(now)
            return
        if not is_night and not quote.twn_price:  # 日盤需富台指價（MDC 通常有；yfinance 回退時可能缺）
            touch_heartbeat(now)
            return
        txf_mid = (bid + ask) / 2
        # 富台指價格：MDC 即時（日/夜盤都真實）；yfinance 回退時，夜盤用估算
        # （yfinance 只有日盤，夜盤凍結在 13:50 → 用 TXF 比例估算）
        twn_est = False
        if quote.twn_mdc:
            twn_price = quote.twn_price
        elif is_night and txf_day_close and twn_day_close:
            twn_price = twn_day_close * (txf_mid / txf_day_close)
            twn_est = True
        else:
            twn_price = quote.twn_price
        spread, z = compute_spread(txf_mid, twn_price, fx_now, baseline["mean"], baseline["std"])

        # 倉位管理：盤中觸發（每分鐘評估；進場 ENTRY_Z=2.0，出場錨定進場 Z±1.5）
        entry = pos.get("entry") or {}
        decision = decide_signal(
            pos["state"], z, spread,
            entry_z=entry.get("z"),
            entry_spread=entry.get("spread"),
            entry_z_thresh=ENTRY_Z, exit_reversion=EXIT_REVERSION, stop_pct=STOP_PCT,
        )
        state = decision.state
        signal = decision.signal
        reason = decision.reason

        # 接近門檻通知（一次性，給 AI 開始盯執行）
        pre_alert_flag = False
        if state == "flat" and abs(z) > PRE_ALERT_Z and pre_alert["armed"]:
            send_telegram(f"⚠️ 接近門檻：Z={z:+.2f}（進場 |Z|>{ENTRY_Z:.0f}，開始盯執行）")
            pre_alert["armed"] = False
            pre_alert_flag = True
        elif abs(z) <= PRE_ALERT_Z:
            pre_alert["armed"] = True

        if signal:
            # 事件驅動 paper 記錄：出場時（state→flat）把「完整交易」直接寫入 paper_trades.csv
            old_state = pos["state"]
            old_entry = pos.get("entry", {})
            cur_vals = {"ts": now, "z": round(float(z), 3), "spread": round(float(spread), 5),
                        "txf": round(txf_mid, 1), "twn": round(twn_price, 1), "reason": reason}
            if state == "flat" and old_state in ("long", "short") and old_entry.get("spread") is not None:
                # 出場：寫交易 + 記錄 exit，保留 entry（進場值）
                entry_sp = float(old_entry["spread"])
                exit_sp = float(spread)
                pnl = (exit_sp - entry_sp) if old_state == "long" else (entry_sp - exit_sp)
                append_trade(
                    entry_ts=old_entry.get("ts", ""), exit_ts=now, direction=old_state,
                    entry_spread=entry_sp, exit_spread=exit_sp,
                    entry_z=old_entry.get("z"), exit_z=round(float(z), 3),
                    entry_txf=old_entry.get("txf"), entry_twn=old_entry.get("twn"),
                    exit_txf=cur_vals.get("txf"), exit_twn=cur_vals.get("twn"),
                    pnl=pnl, reason=reason,
                )
                update_paper_summary()   # 出場後即時更新累計摘要
                pos["exit"] = cur_vals   # 出場值
            else:
                # 進場：記錄 entry，清空上次 exit
                pos["entry"] = cur_vals
                pos["exit"] = None
            pos["state"] = state
            pos["ts"] = now
            save_position(pos)
            # 通知內容（交易者角度：持倉成本 / 平倉損益 / 投入回報）
            if reason == "entry":
                notional = txf_mid * 200
                msg = (f"{signal}\n"
                       f"雙腿：TXF {txf_mid:,.0f}（1口）｜MTWN {twn_price:,.1f}（18口）\n"
                       f"價差 {float(spread):.5f}｜名目 ≈ NT${notional/1e4:,.0f}萬｜保證金 ≈ NT${MARGIN_TWD/1e4:,.0f}萬")
            else:  # revert / stop：平倉損益 + 累計
                pnl_twd = pnl * TXF_NOTIONAL
                ret = pnl_twd / MARGIN_TWD * 100
                cum = {}
                try:
                    cum = json.loads(SUMMARY.read_text(encoding="utf-8"))
                except Exception:
                    pass
                wr = cum.get("win_rate")
                msg = (f"{signal}\n"
                       f"雙腿：TXF {txf_mid:,.0f}｜MTWN {twn_price:,.1f}\n"
                       f"價差 {float(spread):.5f}\n"
                       f"💰 平倉損益：{pnl*1e4:+.1f}bp = NT${pnl_twd:+,.0f}（報酬率 {ret:+.2f}% 保證金）\n"
                       f"📊 累計：{cum.get('trades', 0)} 筆｜勝率 {f'{wr*100:.0f}%' if wr is not None else '-'}｜NT${cum.get('cum_pnl_twd', 0):+,.0f}")
            send_telegram(msg)  # 通知「你」

        # 寫最新狀態（含心跳，供 agent/watchdog 讀）
        res = {
            "ts": now, "heartbeat": now,
            "txf_code": quote.txf_code, "txf_mid": round(txf_mid, 1),
            "twn_sym": quote.twn_sym, "twn_price": round(twn_price, 1),
            "twn_est": twn_est,
            "twn_source": "mdc" if quote.twn_mdc else "yfinance",
            "usdtwd": round(float(fx_now), 4), "spread": round(float(spread), 5),
            "z": round(float(z), 3), "position": state, "signal": signal,
            "pre_alert": pre_alert_flag,
        }
        OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
        OUT_JSON.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

        OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
        header = ",".join(res.keys())
        existing_header = ""
        if OUT_CSV.exists():
            with open(OUT_CSV, encoding="utf-8") as f:
                existing_header = f.readline().strip()
        # schema 演進防護：header 不符就重建（避免欄位錯位，歷史教訓 2026-12）
        if existing_header != header:
            OUT_CSV.write_text(header + "\n", encoding="utf-8")
            if existing_header:
                print(f"[{now}] spread_monitor.csv header 不一致，已重建", file=sys.stderr)
        with open(OUT_CSV, "a", encoding="utf-8") as f:
            f.write(",".join("" if v is None else str(v) for v in res.values()) + "\n")

        tag = {"flat": "觀望", "long": "持多價差", "short": "持空價差"}[state]
        print(f"[{now}] TXF={txf_mid:.0f} TWN={twn_price:.1f}{'(估)' if twn_est else ''} Z={z:+.2f} → {tag}")

    if args.once:
        step()
    elif args.daemon:
        # 常駐模式：監控時段內每分鐘做事，休市休眠；crash 由 launchd KeepAlive 重啟
        while True:
            try:
                if in_monitor_window(datetime.now(), trading_days):
                    step()
            except Exception as e:
                print(f"[daemon] step error: {type(e).__name__}: {e}", file=sys.stderr)
            time.sleep(60)
    elif args.minutes > 0:
        for _ in range(args.minutes):
            step()
            time.sleep(60)
    quote_source.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
