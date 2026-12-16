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
import yfinance as yf
from dotenv import load_dotenv

sys.path.insert(0, str(Path("src").resolve()))
from tw_futures.data.calendar import load_trading_dates  # noqa: E402
from tw_futures.data.session import in_monitor_window  # noqa: E402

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

FX_CACHE = Path("data/sgx/usdtwd_daily.csv")

BID_STALE_SEC = 60   # TXF bid/ask 超過此秒數沒更新 → 視為凍結，重新訂閱

# 富台指即時報價來源：MDC 橋接檔（由 spf-twn/twn_quote.py 寫入）。
# 預設指向 workspace/spf-twn/quote.json；可用環境變數 MDC_QUOTE_JSON 覆寫。
MDC_QUOTE_JSON = Path(
    os.environ.get("MDC_QUOTE_JSON")
    or str(Path(__file__).resolve().parents[2] / "spf-twn" / "quote.json")
)
MDC_STALE_SEC = 60   # quote.json 超過此秒數沒更新 → 視為過期，回退 yfinance


def _fetch_finmind_fx(days: int = 40) -> pd.Series:
    """FinMind TaiwanExchangeRate（USD，來源台銀）→ 每日即期中價。"""
    from tw_futures.data.fx import fetch_usd_twd
    return fetch_usd_twd(days)


def load_fx_daily() -> pd.Series:
    """載入 USD/TWD 日資料（FinMind 台銀即期中價），有近期快取就用快取。

    抓取失敗時回退到舊快取（即使過期），避免監控因網路瞬斷崩潰。
    """
    now = pd.Timestamp.now()
    cached = None
    if FX_CACHE.exists():
        try:
            cached = pd.read_csv(FX_CACHE, index_col=0, parse_dates=True).squeeze()
            if len(cached) and (now.normalize() - cached.index[-1].normalize()).days <= 1:
                return cached
        except Exception:
            cached = None
    try:
        fx = _fetch_finmind_fx()
        if len(fx):
            FX_CACHE.parent.mkdir(parents=True, exist_ok=True)
            fx.to_csv(FX_CACHE)
            return fx
    except Exception as exc:
        print(f"[load_fx_daily] FinMind 失敗，回退快取：{type(exc).__name__}: {exc}", file=sys.stderr)
    if cached is not None and len(cached):
        return cached
    raise RuntimeError("USD/TWD 匯率無快取且 FinMind 抓取失敗")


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


def fetch_twn_price() -> dict:
    """富台指即時價：優先 MDC 橋接檔，過期/缺檔才回退 yfinance。

    回傳：
      {"twn_sym":..., "twn_price":..., "mdc": True, "bid":..., "ask":...}  # MDC 即時
      {"twn_sym":..., "twn_price":...}                                    # yfinance 回退
      {}                                                                   # 都失敗
    """
    if MDC_QUOTE_JSON.exists():
        try:
            q = json.loads(MDC_QUOTE_JSON.read_text(encoding="utf-8"))
            age = (datetime.now() - datetime.fromisoformat(q["ts"])).total_seconds()
            if 0 <= age < MDC_STALE_SEC and q.get("price"):
                return {
                    "twn_sym": q.get("sym"),
                    "twn_price": float(q["price"]),
                    "mdc": True,
                    "bid": q.get("bid"),
                    "ask": q.get("ask"),
                }
        except Exception:
            pass  # 檔案損壞/欄位缺失 → 走 yfinance 回退
    for sym in ["TWN-Z26.SI", "TWN-X26.SI", "TWN-H27.SI", "TWN-F27.SI"]:
        try:
            h = yf.Ticker(sym).history(period="1d", interval="1m", timeout=15)
            if len(h):
                return {"twn_sym": sym, "twn_price": float(h.Close.iloc[-1])}
        except Exception:
            continue
    return {}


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
    fx_daily = load_fx_daily()  # 供 step() 的 FX 快取回退

    import shioaji as sj
    api = sj.Shioaji()
    api.login(api_key=os.environ["SJ_API_KEY"].strip(), secret_key=os.environ["SJ_SEC_KEY"].strip())
    # 近月契約選擇：跳過「已到期/當日已交割」的契約（換月日夜盤要自動換次月）
    _cands = api.contracts.futures("TXF")
    _now = pd.Timestamp.now()
    txf = None
    for _c in _cands:
        _ltd = pd.Timestamp(getattr(_c, "last_trading_date", pd.NaT))
        if pd.isna(_ltd):
            txf = _c
            break
        # 最後交易日「當天」14:00 後（夜盤）已換次月 → 條件不成立，往下找
        if _ltd > _now.normalize() or (_ltd == _now.normalize() and _now.hour < 14):
            txf = _c
            break
    if txf is None:
        txf = _cands[0]
    print(f"TXF 近月 = {txf.code}")

    txf_latest = {}
    @api.on_bidask_fop_v1()
    def on_fop(bidask):
        if bidask.code == txf.code and len(bidask.bid_price) and bidask.bid_price[0]:
            txf_latest["bid"] = float(bidask.bid_price[0])
            txf_latest["ask"] = float(bidask.ask_price[0])
            txf_latest["ts"] = datetime.now().isoformat(timespec="seconds")
    api.subscribe(txf, quote_type=sj.QuoteType.BidAsk)
    time.sleep(3)

    pos = load_position()
    print(f"目前倉位：{pos['state']}")

    last_resub = {"ts": None}  # 節流：避免休市時段每分鐘重複 resubscribe
    pre_alert = {"armed": True}  # 接近門檻通知的一次性開關

    def step():
        twn = fetch_twn_price()
        # FX 用 FinMind 日頻（台銀即期中價）最後一筆，不再依賴 yfinance TWD=X
        try:
            fx_now = float(fx_daily.iloc[-1])
        except Exception:
            fx_now = None
        bid = txf_latest.get("bid")
        ask = txf_latest.get("ask")
        now_dt = datetime.now()
        now = now_dt.isoformat(timespec="seconds")
        is_night = now_dt.hour >= 15 or now_dt.hour < 5
        # B2: bid/ask 凍結偵測 + 自動重新訂閱（Shioaji 斷線後 callback 不再更新）
        _hb_ts = txf_latest.get("ts")
        if _hb_ts:
            try:
                _age = (now_dt - datetime.fromisoformat(_hb_ts)).total_seconds()
            except Exception:
                _age = 0.0
        else:
            _age = BID_STALE_SEC + 1  # 從沒收到過 bid/ask → 強制重訂
        if _age > BID_STALE_SEC and (last_resub["ts"] is None or (now_dt - last_resub["ts"]).total_seconds() > BID_STALE_SEC):
            try:
                api.subscribe(txf, quote_type=sj.QuoteType.BidAsk)
                last_resub["ts"] = now_dt
                print(f"[{now}] bid/ask 停滯 {_age:.0f}s，已重新訂閱", file=sys.stderr)
            except Exception as _e:
                print(f"[{now}] resubscribe 失敗：{type(_e).__name__}: {_e}", file=sys.stderr)
        if not bid or not fx_now:
            touch_heartbeat(now)
            return
        if not is_night and not twn:  # 日盤需富台指價（MDC 通常有；yfinance 回退時可能缺）
            touch_heartbeat(now)
            return
        txf_mid = (bid + ask) / 2
        # 富台指價格：MDC 即時（日/夜盤都真實）；yfinance 回退時，夜盤用估算
        # （yfinance 只有日盤，夜盤凍結在 13:50 → 用 TXF 比例估算）
        twn_est = False
        if twn.get("mdc"):
            twn_price = twn["twn_price"]
        elif is_night and txf_day_close and twn_day_close:
            twn_price = twn_day_close * (txf_mid / txf_day_close)
            twn_est = True
        else:
            twn_price = twn["twn_price"]
        # 匯率：加權係數 w=0.25（OpenClaw v3 六年掃描：w=0.25/W10 最優 Sharpe 1.6；
        # w=1 把「SGX 未定價的匯率變動」當背離訊號 → 深尾部 MDD -12%）
        spread = np.log(txf_mid) - np.log(twn_price) - W_COEF * np.log(float(fx_now))
        z = (spread - baseline["mean"]) / baseline["std"]

        # 倉位管理：盤中觸發（每分鐘評估；進場 ENTRY_Z=2.0，出場錨定進場 Z±1.5）
        state = pos["state"]
        signal = None
        reason = None
        entry_z = pos.get("entry", {}).get("z")
        if state == "flat":
            if z < -ENTRY_Z:
                state = "long"; signal = f"🟢 買入訊號（做多價差）：Z={z:+.2f}"; reason = "entry"
            elif z > ENTRY_Z:
                state = "short"; signal = f"🔴 買入訊號（做空價差）：Z={z:+.2f}"; reason = "entry"
        elif state == "long":
            if entry_z is not None and z >= entry_z + EXIT_REVERSION:
                state = "flat"; signal = f"⚪ 平倉訊號（做多價差了結）：Z={z:+.2f}"; reason = "revert"
            elif pos.get("entry") and (spread - pos["entry"].get("spread", spread)) < -STOP_PCT:
                state = "flat"; signal = "⛔ 停損訊號（做多價差，-3% 安全網）"; reason = "stop"
        elif state == "short":
            if entry_z is not None and z <= entry_z - EXIT_REVERSION:
                state = "flat"; signal = f"⚪ 平倉訊號（做空價差了結）：Z={z:+.2f}"; reason = "revert"
            elif pos.get("entry") and (pos["entry"].get("spread", spread) - spread) < -STOP_PCT:
                state = "flat"; signal = "⛔ 停損訊號（做空價差，-3% 安全網）"; reason = "stop"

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
            "txf_code": txf.code, "txf_mid": round(txf_mid, 1),
            "twn_sym": twn.get("twn_sym"), "twn_price": round(twn_price, 1),
            "twn_est": twn_est,
            "twn_source": "mdc" if twn.get("mdc") else "yfinance",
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
    api.logout()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
