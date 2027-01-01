#!/usr/bin/env python3
"""台指期(TXF) vs 富台指(TWN) 價差即時監控 + 訊號 + 倉位管理 + 通知（PAPER，不下單）。

資料源：
   - 訊號：TXF／MTWN 近次月真實雙腿委託簿 + 指定合約配對基準
   - 舊 TWN 中價／成交價歷史僅供觀察，不觸發交易訊號

訊號（5 分鐘級回測驗證，2026-12 定案）：Z-score，進場 |Z|>2.0、出場 = 即時 Z 收斂進場 Z±1.5、-3% 停損、10 日窗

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
from contextlib import contextmanager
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
from tw_futures.monitor import compute_spread, make_quote_source
from tw_futures.monitor.manual_mode import load_manual_mode  # noqa: E402
from tw_futures.monitor.executable import POLICY, TAIPEI, evaluate, sgx_inputs  # noqa: E402
from tw_futures.execution.live_order import submit_live_spread  # noqa: E402
from tw_futures.execution.kill_switch import KillSwitch  # noqa: E402
from tw_futures.broker.live_brokers import build_live_brokers  # noqa: E402
if __package__:
    from .publish_dashboard_history import atomic_text
else:
    from publish_dashboard_history import atomic_text

OUT_CSV = Path("data/sgx/spread_monitor.csv")
OUT_JSON = Path("reports/sgx/spread_signal.json")
POSITION = Path("data/sgx/position.json")
MANUAL_MODE_PATH = Path("data/sgx/manual_mode.json")
PENDING_POSITION = Path("data/sgx/position.pending.json")
TRADES = Path("reports/paper/paper_trades.csv")
EXIT_BATCHES = Path("reports/paper/paper_exit_batches.csv")
SUMMARY = Path("reports/paper/paper_summary.json")
TWN_DEPTH = Path(os.environ.get("SPREAD_TWN_DEPTH_JSON", "data/sgx/twn_depth.json"))
MTWN_DEPTH = Path(os.environ.get("SPREAD_MTWN_DEPTH_JSON", "data/sgx/mtwn_depth.json"))
PAIR_BASELINES = Path("data/sgx/pair_baselines.json")
CONTRACT_AUDIT = Path("data/sgx/contract_decisions.jsonl")
TXF_NOTIONAL = 9_000_000  # 台指期 1 口名目（台股 45000 × 200），供台幣 P&L 換算

ENTRY_Z = 2.0          # 盤中進場門檻（追求高報酬：全期 CAGR +10.4%/年、夏普 2.02；OOS +5256bp、年化 24.2%、MDD -3.22%）
EXIT_REVERSION = 1.5   # 出場 = 即時 Z 收斂進場 Z ± 1.5（Z 用 load_baseline 滾動，2026-12-31 定案）
STOP_PCT = 0.03        # live 安全網：-3% 日內硬停損（寬到平常不觸發，只防結構性斷裂）
PRE_ALERT_Z = 1.6      # 接近門檻預警：|Z| 超過此值但未達進場，就通知（接近但尚未觸發）
PRE_EXIT_GAP = 0.4     # 接近平倉緩衝：平倉門檻前 0.4 就提醒
WINDOW = 10
W_COEF = 0.25     # 匯率加權係數（s(w) = ln(TXF) − ln(TWN) − w×ln(FX)）


def load_position() -> dict:
    require_no_pending_position()
    if POSITION.exists():
        pos = json.loads(POSITION.read_text(encoding="utf-8"))
        if not isinstance(pos, dict) or pos.get("state") not in ("flat", "long", "short"):
            raise ValueError("invalid PAPER position; reconcile before running")
        if pos["state"] != "flat" and not isinstance(pos.get("entry"), dict):
            raise ValueError("PAPER position lacks entry; reconcile before running")
        return pos
    return {"state": "flat", "entry": None, "ts": None}


def save_position(pos: dict):
    atomic_text(POSITION, json.dumps(pos, ensure_ascii=False, indent=2))


def require_no_pending_position() -> None:
    if PENDING_POSITION.exists():
        raise RuntimeError("incomplete PAPER transition; reconcile position and ledger before running")


@contextmanager
def paper_writer_lock(path: Path):
    """Hold an OS lock for the lifetime of this monitor process."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("cannot acquire PAPER monitor writer lock") from exc
        yield


@contextmanager
def paper_transition(previous: dict, updated: dict):
    """Leave reconciliation evidence and block on any interrupted multi-file write."""
    PENDING_POSITION.parent.mkdir(parents=True, exist_ok=True)
    with PENDING_POSITION.open("x", encoding="utf-8") as pending:
        json.dump({"before": previous, "after": updated}, pending, ensure_ascii=False, allow_nan=False)
        pending.flush()
        os.fsync(pending.fileno())
    yield
    PENDING_POSITION.unlink()


def append_entry(ts: str, direction: str, spread: float, z, txf, twn,
                 reason: str = "entry") -> None:
    """開倉事件：進場時 append 一筆「未平倉」紀錄（exit 欄位留空），
    供複核第二軌獨立核對目前部位（2026-12-25 起）。平倉時由 append_trade 另寫完整一筆。"""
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
        w.writerow([ts, "", direction, 1, 18,
                    f"{spread:.5f}", "", f"{z}", "",
                    f"{txf:.1f}", f"{twn:.1f}", "", "",
                    "", "", reason])


def append_trade(entry_ts: str, exit_ts: str, direction: str, entry_spread: float,
                 exit_spread: float, entry_z, exit_z, entry_txf, entry_twn,
                 exit_txf, exit_twn, pnl: float, reason: str) -> None:
    """事件驅動：出場時回填「進場時寫的未平倉 entry 列」的 exit 欄（不另寫一列）。

    口數固定「最小單位」1 TXF : 18 MTWN；記錄雙腿進/出場價，供對帳與報告。
    若找不到對應的 entry 列（異常），則 fallback 另寫一筆完整交易，避免丟失。
    """
    import csv
    fields = ["entry_ts", "exit_ts", "dir", "txf_qty", "mtwn_qty",
              "entry_spread", "exit_spread", "entry_z", "exit_z",
              "entry_txf", "entry_twn", "exit_txf", "exit_twn",
              "pnl", "pnl_twd", "reason"]
    TRADES.parent.mkdir(parents=True, exist_ok=True)
    new_row = [entry_ts, exit_ts, direction, 1, 18,
               f"{entry_spread:.5f}", f"{exit_spread:.5f}", f"{entry_z}", f"{exit_z}",
               f"{entry_txf:.1f}", f"{entry_twn:.1f}", f"{exit_txf:.1f}", f"{exit_twn:.1f}",
               f"{pnl:.5f}", f"{pnl * TXF_NOTIONAL:.0f}", reason]

    if not TRADES.exists():
        with open(TRADES, "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerow(fields)
            csv.writer(f).writerow(new_row)
        return

    # 找「entry_ts 匹配且 exit_ts 空」的未平倉列，回填 exit 欄
    rows = []
    filled = False
    with open(TRADES, encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        for r in reader:
            if r and r[0] == entry_ts and (len(r) < 2 or r[1] == ""):
                r = new_row
                filled = True
            rows.append(r)
    if not filled:
        rows.append(new_row)  # 找不到 entry 列 → fallback 另寫
    with open(TRADES, "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(rows)


def append_exit_batch(entry: dict, ts: str, round_no: int, exec_qty: dict,
                      prices: dict, reason: str) -> None:
    """分批平倉的每輪明細（2026-12-24 定案：整批一筆在 paper_trades.csv，
    這裡每輪一筆供複核/日報對帳）。"""
    import csv
    fields = ["entry_ts", "round", "ts", "txf", "txf_qty", "twn", "twn_qty",
              "mtwn", "mtwn_qty", "spread", "z", "pnl", "cum_pnl", "reason"]
    entry_sp = float(entry["spread"])
    # 本輪 pnl：做空 = entry−本輪價差 × 本輪微權重 / 18（1 TWN = 10 微）
    weight = (int(exec_qty["mtwn"]) + 10 * int(exec_qty["twn"])) / 18.0
    direction = entry.get("dir") or "short"
    pnl = ((entry_sp - prices["spread"]) if direction == "short"
           else (prices["spread"] - entry_sp)) * weight
    # cum_pnl：同一 entry_ts 的歷輪加總
    cum = 0.0
    if EXIT_BATCHES.exists():
        with open(EXIT_BATCHES, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if row.get("entry_ts") == entry.get("ts", ""):
                    cum += float(row["pnl"])
    EXIT_BATCHES.parent.mkdir(parents=True, exist_ok=True)
    first = not EXIT_BATCHES.exists()
    with open(EXIT_BATCHES, "a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if first:
            w.writerow(fields)
        w.writerow([entry.get("ts", ""), round_no, ts,
                    prices.get("txf"), exec_qty["txf"],
                    prices.get("twn"), exec_qty["twn"],
                    prices.get("mtwn"), exec_qty["mtwn"],
                    f"{prices['spread']:.5f}", f"{prices['z']}",
                    f"{pnl:.5f}", f"{cum + pnl:.5f}", reason])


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
    atomic_text(SUMMARY, json.dumps(summary, ensure_ascii=False, indent=2))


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
    # shift(1)：baseline 排除當天收盤，與回測（backtest_*spread.py）一致，避免 look-ahead（2026-12-28）
    return {
        "asof": str(both.index[-1].date()),
        "mean": float(spread.rolling(WINDOW).mean().shift(1).iloc[-1]),
        "std": float(spread.rolling(WINDOW).std().shift(1).iloc[-1]),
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


def touch_heartbeat(now: str, reason="market_closed") -> None:
    """無法評估時不可沿用上一輪訊號；保留舊參考點位。
    休市/評估失敗時把 spread/z 也寫 None，避免圖表顯示過期的階梯狀假訊號（2026-12-28）。"""
    try:
        res = json.loads(OUT_JSON.read_text(encoding="utf-8")) if OUT_JSON.exists() else {}
    except Exception:
        res = {}
    res["heartbeat"] = now
    res.update(signal=None, pre_alert=False, spread=None, z=None,
               execution_check={"policy": POLICY, "mode": "PAPER", "status": "blocked", "reason": reason})
    atomic_text(OUT_JSON, json.dumps(res, ensure_ascii=False, indent=2))


def check_execution(quote, pos, now_dt, baseline_stats, entry_z=ENTRY_Z, exit_reversion=EXIT_REVERSION):
    if not baseline_stats:
        return {"policy": POLICY, "mode": "PAPER", "status": "blocked", "pair": None,
                "txf_candidates": [c.code for c in quote.txf_contracts], "reason": "baseline_unavailable"}, None, None
    try:
        twn_cts, twn_books = sgx_inputs(json.loads(TWN_DEPTH.read_text(encoding="utf-8")), now_dt, root="TWN")
        mtwn_cts, mtwn_books = sgx_inputs(json.loads(MTWN_DEPTH.read_text(encoding="utf-8")), now_dt, root="MTWN")
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {"policy": POLICY, "mode": "PAPER", "status": "blocked", "pair": None,
                "txf_candidates": [c.code for c in quote.txf_contracts], "reason": "sgx_exchange_depth_unavailable"}, None, None
    fx = quote.fx_usdtwd if quote.fx_asof and 0 <= (now_dt.date() - quote.fx_asof).days <= 4 else None
    books = {**quote.txf_books, **twn_books, **mtwn_books}
    check, execution = evaluate((*quote.txf_contracts, *twn_cts, *mtwn_cts),
                                books, baseline_stats, pos,
                                fx, now_dt, entry_z=entry_z, exit_reversion=exit_reversion,
                                stop_pct=STOP_PCT)
    return check, execution, books


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--minutes", type=int, default=0)
    ap.add_argument("--daemon", action="store_true", help="常駐：自行判斷監控時段，休市休眠")
    args = ap.parse_args()
    with paper_writer_lock(POSITION.with_suffix(".lock")):
        return run_monitor(args)


def run_monitor(args) -> int:
    pos = load_position()
    load_dotenv(".env")  # 先載入 .env（FINMIND_TOKEN / SJ_*），供下方抓取/登入使用
    trading_days = load_trading_dates()  # 交易日曆（空 set → 只排除週末）

    try:
        baseline = load_baseline()
        if not np.isfinite(baseline["mean"]) or not np.isfinite(baseline["std"]) or baseline["std"] <= 0:
            raise ValueError("invalid reference baseline")
    except (OSError, ValueError, RuntimeError, KeyError, IndexError) as exc:
        baseline = None
        print(f"參考圖歷史基準無法讀取：{type(exc).__name__}", file=sys.stderr)

    txf_day_close, twn_day_close = load_day_closes()
    print(f"日盤收盤基準：TXF={txf_day_close} TWN={twn_day_close}（夜盤估算富台指用）")

    quote_source = make_quote_source("shioaji")
    quote_source.start()
    print("TXF 報價源已啟動（永豐 Shioaji + MDC + FinMind FX）")

    # LIVE 下單（需三道鎖：production＋mode=live＋--confirm-live＋ENABLE_LIVE_TRADING=true）
    live_brokers = None
    if os.environ.get("ENABLE_LIVE_TRADING", "").lower() == "true":
        try:
            live_brokers = build_live_brokers("config/config.yaml", "../spf-twn/config.json")
            print("LIVE 模式：3 腿 broker 已建立（TXF Shioaji + TWN/MTWN SOR）", flush=True)
        except Exception as exc:
            print(f"LIVE broker 建立失敗：{type(exc).__name__}: {exc}", file=sys.stderr)
            live_brokers = None

    print(f"目前倉位：{pos['state']}", flush=True)

    last_audit = None
    pre_alerted = False  # 已在「接近門檻」狀態並通知過（debounce，跨回門檻下才重置）
    exit_alerted = False  # 接近平倉 debounce

    def step():
        nonlocal last_audit, pos, pre_alerted, exit_alerted
        require_no_pending_position()
        now_dt = datetime.now(TAIPEI)
        if not in_monitor_window(now_dt.replace(tzinfo=None), trading_days):
            touch_heartbeat(now_dt.replace(tzinfo=None).isoformat(timespec="seconds"))
            return
        quote = quote_source.fetch()
        fx_now = quote.fx_usdtwd
        bid = quote.txf_bid
        ask = quote.txf_ask
        now_dt = datetime.now(TAIPEI)
        now = now_dt.replace(tzinfo=None).isoformat(timespec="seconds")
        mode = load_manual_mode(MANUAL_MODE_PATH)
        entry_z = mode.entry_z if mode.enabled else ENTRY_Z
        exit_rev = mode.exit_reversion if mode.enabled else EXIT_REVERSION
        check, execution, books = check_execution(quote, pos, now_dt, baseline, entry_z, exit_rev)
        check["evaluated_at"] = now_dt.isoformat()
        summary = {k: v for k, v in check.items() if k not in ("sides", "quote_times", "evaluated_at")}
        if summary != last_audit or execution:
            CONTRACT_AUDIT.parent.mkdir(parents=True, exist_ok=True)
            with CONTRACT_AUDIT.open("a", encoding="utf-8") as audit:
                audit.write(json.dumps({"ts": now_dt.isoformat(timespec="seconds"), **check}, ensure_ascii=False) + "\n")
            last_audit = summary
        is_night = now_dt.hour >= 15 or now_dt.hour < 5
        txf_mid = (bid + ask) / 2 if bid and ask else None
        # 富台指價格：MDC 即時（日/夜盤都真實）；yfinance 回退時，夜盤用估算
        # （yfinance 只有日盤，夜盤凍結在 13:50 → 用 TXF 比例估算）
        twn_est = False
        if quote.twn_mdc:
            twn_price = quote.twn_price
        elif is_night and txf_mid and txf_day_close and twn_day_close:
            twn_price = twn_day_close * (txf_mid / txf_day_close)
            twn_est = True
        else:
            twn_price = quote.twn_price
        spread, z = (compute_spread(txf_mid, twn_price, fx_now, baseline["mean"], baseline["std"])
                     if baseline and all(v and np.isfinite(v) and v > 0 for v in (txf_mid, twn_price, fx_now))
                     else (None, None))

        # 看板主顯示「成交側 z」（與執行一致）：持倉用平倉側、空手用最接近進場門檻側。
        sides = check.get("sides") or {}
        if pos["state"] == "short":
            active = sides.get("buy")      # 平倉 = 買回
        elif pos["state"] == "long":
            active = sides.get("sell")     # 平倉 = 賣出
        else:
            b, s = sides.get("buy"), sides.get("sell")
            active = s if (s and s.get("z") is not None and
                           (not b or b.get("z") is None or abs(s["z"]) >= abs(b["z"]))) else b
        if active and active.get("z") is not None:
            z, spread = active["z"], active["spread"]
        elif check.get("reason") == "no_liquid_synchronized_pair":
            # 夜盤流動性不足（無合格配對）但報價正常 → 保留中價 z/spread 供看板/CSV，
            # 不誤傳成訊號（signal 仍為 None、不下單）。
            pass
        else:
            # 其他 blocked（壞報價/缺深度）→ 中價 z 不準，設 None 避免誤傳成訊號。
            z, spread = None, None

        held_entry_z = (pos.get("entry") or {}).get("z")
        near_exit = False
        if pos["state"] == "short" and held_entry_z is not None and z is not None:
            near_exit = z <= held_entry_z - (EXIT_REVERSION - PRE_EXIT_GAP)
        elif pos["state"] == "long" and held_entry_z is not None and z is not None:
            near_exit = z >= held_entry_z + (EXIT_REVERSION - PRE_EXIT_GAP)

        near_threshold = (pos["state"] == "flat" and z is not None and abs(z) > PRE_ALERT_Z)

        signal = None
        if execution:
            decision, prices = execution
            state, signal, reason = decision.state, f"[PAPER] {decision.signal}", decision.reason
            # 事件驅動 paper 記錄：出場時（state→flat）把「完整交易」直接寫入 paper_trades.csv；
            # 分批平倉（2026-12-24）：每輪平 min(深度,剩餘)，剩餘>0 部位維持並記明細檔。
            old_state = pos["state"]
            old_entry = pos.get("entry") or {}
            cur_vals = {"ts": now, **prices}
            closing = state == "flat" and old_state in ("long", "short")
            if closing and old_entry.get("spread") is None:
                raise ValueError("PAPER close lacks entry spread; reconcile before running")
            if closing:
                exec_qty = prices.get("exec_qty") or dict(QTY)
                remaining = prices.get("remaining") or dict(QTY)
                new_remaining = {k: int(remaining[k]) - int(exec_qty[k])
                                 for k in ("txf", "twn", "mtwn")}
                round_no = int(pos.get("rounds_done") or 0) + 1
                append_exit_batch(old_entry, now, round_no, exec_qty, prices, reason)
                if all(v <= 0 for v in new_remaining.values()):
                    # 最後一輪 → flat：整批一筆 + 更新 summary
                    entry_sp = float(old_entry["spread"])
                    exit_sp = cur_vals["spread"]
                    pnl = (exit_sp - entry_sp) if old_state == "long" else (entry_sp - exit_sp)
                    updated = {**pos, "state": state, "ts": now,
                               "entry": old_entry, "exit": cur_vals,
                               "remaining": None, "rounds_done": round_no}
                    with paper_transition(pos, updated):
                        append_trade(
                            entry_ts=old_entry.get("ts", ""), exit_ts=now, direction=old_state,
                            entry_spread=entry_sp, exit_spread=exit_sp,
                            entry_z=old_entry.get("z"), exit_z=cur_vals["z"],
                            entry_txf=old_entry.get("txf"), entry_twn=old_entry.get("twn"),
                            exit_txf=cur_vals.get("txf"), exit_twn=cur_vals.get("twn"),
                            pnl=pnl,
                            reason=(f"batched_exit(共{round_no}輪)" if round_no > 1 else reason),
                        )
                        update_paper_summary()
                        save_position(updated)
                    pos = updated
                    txf_side, twn_side = ("買", "賣") if check["action"] == "buy" else ("賣", "買")
                    send_telegram(f"{signal}\n{txf_side} {prices['txf_code']} {prices['txf']:g} ×1｜"
                                  f"{twn_side} {prices['twn_code']} {prices['twn']:g} ×1 + "
                                  f"{prices['mtwn_code']} {prices['mtwn']:g} ×8")
                else:
                    # 分批的一輪：部位維持、更新剩餘、記明細
                    updated = {**pos, "remaining": new_remaining,
                               "rounds_done": round_no, "ts": now}
                    with paper_transition(pos, updated):
                        save_position(updated)
                    pos = updated
                    send_telegram(f"📦 [PAPER] 分批平倉第{round_no}輪："
                                  f"MTWN×{exec_qty['mtwn']}（剩 {new_remaining['mtwn']}）｜{reason}")
            else:
                opening = old_state == "flat" and state in ("long", "short")
                updated = {**pos, "state": state, "ts": now,
                           "entry": cur_vals, "exit": None,
                           "remaining": dict(QTY), "rounds_done": 0}
                with paper_transition(pos, updated):
                    if opening:
                        # 開倉事件：先寫一筆未平倉紀錄（供複核第二軌獨立核對部位）
                        append_entry(now, state, cur_vals["spread"], cur_vals["z"],
                                     cur_vals["txf"], cur_vals["twn"])
                    save_position(updated)
                pos = updated
                txf_side, twn_side = ("買", "賣") if check["action"] == "buy" else ("賣", "買")
                send_telegram(f"{signal}\n{txf_side} {prices['txf_code']} {prices['txf']:g} ×1｜"
                              f"{twn_side} {prices['twn_code']} {prices['twn']:g} ×1 + "
                              f"{prices['mtwn_code']} {prices['mtwn']:g} ×8")

            # LIVE 下單（附加在 PAPER 記錄之後；PAPER 記錄保持不變供複核）
            if live_brokers is not None and check.get("action") and check.get("reason") is None:
                reduce_only = closing
                fills, incident, gate_reason = submit_live_spread(
                    prices, books, check["action"], *live_brokers,
                    kill_active=KillSwitch().active, margin_sufficient=True, qty_available=True,
                    reduce_only=reduce_only, reason=reason)
                if gate_reason:
                    send_telegram(f"⚠️ [LIVE] 執行前 gate 阻擋：{gate_reason}")
                elif incident is not None:
                    send_telegram(f"⚠️ [LIVE] 3 腿下單未完成，請人工對帳：{incident}")
                elif fills:
                    send_telegram(f"✅ [LIVE] 下單成交：{signal}")

        # 接近門檻預警：|Z| 跨過 PRE_ALERT_Z 但尚未進場 → 通知一次（debounce）
        if near_threshold and not pre_alerted:
            send_telegram(f"🟡 接近門檻：Z={z:+.2f}（|Z|>{PRE_ALERT_Z}，未達進場 |Z|>{ENTRY_Z}）")
            pre_alerted = True
        elif not near_threshold:
            pre_alerted = False

        # 接近平倉預警：持倉中 Z 接近平倉門檻 → 通知一次（debounce）
        if near_exit and not exit_alerted:
            exit_target = (held_entry_z - EXIT_REVERSION) if pos["state"] == "short" else (held_entry_z + EXIT_REVERSION)
            depth_warn = "；MTWN 深度不足，平倉恐被擋" if check.get("reason") == "held_exit_depth_insufficient" else ""
            send_telegram(f"🟡 接近平倉：Z={z:+.2f}（平倉門檻 Z≈{exit_target:+.2f}{depth_warn}）")
            exit_alerted = True
        elif not near_exit:
            exit_alerted = False

        # 寫最新狀態（含心跳，供 agent/watchdog 讀）
        res = {
            "ts": now, "heartbeat": now,
            "txf_code": quote.txf_code, "txf_mid": round(txf_mid, 1) if txf_mid else None,
            "twn_sym": quote.twn_sym, "twn_price": round(twn_price, 1) if twn_price else None,
            "twn_est": twn_est,
            "twn_source": "mdc" if quote.twn_mdc else "yfinance",
            "usdtwd": round(float(fx_now), 4) if fx_now else None,
            "spread": round(spread, 5) if spread is not None else None,
            "z": round(z, 3) if z is not None else None, "position": pos["state"], "signal": signal,
            "position_ts": (pos.get("entry") or {}).get("ts"),
            "pre_alert": near_threshold,
        }
        atomic_text(OUT_JSON, json.dumps({**res, "execution_check": check}, ensure_ascii=False, indent=2))
        if spread is None:
            return

        OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
        # Preserve the historical CSV schema; it is a reference series only.
        # position_ts 只供看板即時持倉（spread_signal.json），不進歷史 CSV（避免 header 漂移）。
        ref = {k: v for k, v in res.items() if k != "position_ts"}
        ref["signal"] = None
        header = ",".join(ref.keys())
        existing_header = ""
        if OUT_CSV.exists():
            with open(OUT_CSV, encoding="utf-8") as f:
                existing_header = f.readline().strip()
        if existing_header != header:
            if existing_header:
                print(f"[{now}] spread_monitor.csv 格式不符，保留原檔不覆寫", file=sys.stderr)
                return
            OUT_CSV.write_text(header + "\n", encoding="utf-8")
        with open(OUT_CSV, "a", encoding="utf-8") as f:
            f.write(",".join("" if v is None else str(v) for v in ref.values()) + "\n")

        txfs = "—" if txf_mid is None else f"{txf_mid:.0f}"
        twns = "—" if twn_price is None else f"{twn_price:.1f}"
        zs = "—" if z is None else f"{z:+.2f}"
        print(f"[{now}] 參考 TXF={txfs} TWN={twns} Z={zs}｜PAPER {check['status']}")

    if args.once:
        step()
    elif args.daemon:
        # 常駐模式：監控時段內每分鐘做事，休市休眠；crash 由 launchd KeepAlive 重啟
        while True:
            try:
                step()
            except Exception as e:
                print(f"[daemon] step error: {type(e).__name__}: {e}", file=sys.stderr)
                try:
                    touch_heartbeat(datetime.now(TAIPEI).replace(tzinfo=None).isoformat(timespec="seconds"), "evaluation_failed")
                except OSError as exc:
                    print(f"[daemon] status write error: {type(exc).__name__}", file=sys.stderr)
            time.sleep(60)
    elif args.minutes > 0:
        for _ in range(args.minutes):
            step()
            time.sleep(60)
    quote_source.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
