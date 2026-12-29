"""永豐報價源：TXF 用 Shioaji bid/ask、TWN 用 MDC 橋接（yfinance 回退）、FX 用 FinMind。

把 monitor_spread.py 的「看盤」邏輯抽到這裡，監控主程式只透過 QuoteSource 介面取價。
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import date, datetime, time as clock
from pathlib import Path
from threading import Lock

from tw_futures.data.fx import load_fx_daily

from .quote_source import Quote, QuoteSource
from .executable import Book, Contract, TAIPEI, active_months

# 與 monitor_spread.py 一致的常數
BID_STALE_SEC = 60          # TXF bid/ask 停滯秒數 → 重新訂閱
MDC_STALE_SEC = 60          # quote.json 過期秒數 → yfinance 回退
STALE_RELOGIN_SEC = 300     # TXF 報價連續停滯 > 5 分鐘 → 整會話重登（自癒半死會話）

# MDC 橋接檔（spf-twn/twn_quote.py 寫入）；預設 workspace/spf-twn/quote.json
# 注意：本檔在 src/tw_futures/monitor/，要往上 4 層才到 workspace（default-workspace）。
MDC_QUOTE_JSON = Path(
    os.environ.get("MDC_QUOTE_JSON")
    or str(Path(__file__).resolve().parents[4] / "spf-twn" / "quote.json")
)

# yfinance 富台指近月符號（MDC 缺檔/過期時回退）
_TWN_FALLBACK_SYMS = ["TWN-Z26.SI", "TWN-X26.SI", "TWN-H27.SI", "TWN-F27.SI"]


def monthly_txf(candidates):
    """Filter weeklies and continuous aliases; require vendor month and expiry."""
    found = {}
    for c in candidates:
        try:
            month = str(c.delivery_month).replace("/", "").replace("-", "")
            month_date = date.fromisoformat(f"{month[:4]}-{month[4:]}-01")
            delivery = date.fromisoformat(str(c.delivery_date).replace("/", "-"))
            expected = f"TXF{'ABCDEFGHIJKL'[month_date.month - 1]}{month_date.year % 10}"
            if c.code != expected or delivery.strftime("%Y%m") != month:
                continue
            found[c.code] = (Contract("TXF", c.code, month, datetime.combine(delivery, clock(13, 30), TAIPEI)), c)
        except (AttributeError, TypeError, ValueError):
            continue
    return found


class ShioajiMdcQuoteSource(QuoteSource):
    """永豐：Shioaji（TXF）＋ MDC 橋接（TWN）＋ FinMind（FX）。"""

    def __init__(self) -> None:
        self._api = None
        self._catalog = {}
        self._subscribed = set()
        self._txf_latest: dict[str, Book] = {}
        self._book_lock = Lock()
        self._fx_daily = None
        self._fx_attempted = None
        self._last_resub = {}
        self._stale_since = None  # TXF 報價開始停滯的時間（自癒用）

    # ------------------------------------------------------------------ 啟動
    def start(self) -> None:
        import shioaji as sj

        api = sj.Shioaji()
        api.login(
            api_key=os.environ["SJ_API_KEY"].strip(),
            secret_key=os.environ["SJ_SEC_KEY"].strip(),
        )
        self._api = api

        @api.on_bidask_fop_v1()
        def on_fop(bidask):
            try:
                stamp = bidask.datetime
                if not isinstance(stamp, datetime) or getattr(bidask, "simtrade", False):
                    return
                stamp = stamp.replace(tzinfo=TAIPEI) if stamp.tzinfo is None else stamp
                book = Book(stamp, float(bidask.bid_price[0]), float(bidask.ask_price[0]),
                            int(bidask.bid_volume[0]), int(bidask.ask_volume[0]))
            except (AttributeError, IndexError, TypeError, ValueError):
                return
            with self._book_lock:
                previous = self._txf_latest.get(bidask.code)
                if previous is None or book.ts >= previous.ts:
                    self._txf_latest[bidask.code] = book

        self._update_subscriptions(datetime.now(TAIPEI))
        time.sleep(3)

    # ------------------------------------------------------------------ 抓價
    def fetch(self) -> Quote:
        twn = self._fetch_twn()  # reference only; never supplies MTWN execution depth
        fx_now = self._fx_now()
        now_dt = datetime.now(TAIPEI)
        candidates = self._update_subscriptions(now_dt)
        with self._book_lock:
            books = {c.code: self._txf_latest[c.code] for c in candidates if c.code in self._txf_latest}
        front = candidates[0].code if candidates else None
        b = books.get(front)
        if b and not (0 <= (now_dt - b.ts).total_seconds() <= BID_STALE_SEC and 0 < b.bid <= b.ask):
            b = None

        # 自癒（2026-12-29）：TXF 報價連續停滯 > STALE_RELOGIN_SEC → 整會話重登。
        # 修「訂閱仍在但資料不進來」的半死會話（重複發生：12/28×2、12/29）。
        if b is None:
            if self._stale_since is None:
                self._stale_since = now_dt
            elif (now_dt - self._stale_since).total_seconds() >= STALE_RELOGIN_SEC:
                print(f"TXF 報價停滯 {(now_dt - self._stale_since).total_seconds():.0f}s → 重登",
                      file=sys.stderr)
                if self._relogin():
                    self._subscribed.clear()
                    self._txf_latest.clear()
                    self._update_subscriptions(now_dt)
                self._stale_since = None
        else:
            self._stale_since = None

        return Quote(
            txf_bid=b.bid if b else None,
            txf_ask=b.ask if b else None,
            txf_code=front,
            twn_sym=twn.get("twn_sym"),
            twn_price=twn.get("twn_price"),
            twn_mdc=bool(twn.get("mdc")),
            fx_usdtwd=fx_now,
            ts=now_dt.isoformat(timespec="seconds"),
            txf_contracts=tuple(candidates),
            txf_books=books,
            fx_asof=self._fx_daily.index[-1].date() if self._fx_daily is not None and len(self._fx_daily) else None,
        )

    def close(self) -> None:
        if self._api is not None:
            try:
                self._api.logout()
            except Exception:
                pass
            self._api = None

    # ------------------------------------------------------------------ 內部
    def _relogin(self) -> bool:
        """Shioaji 會話斷線（contracts 查詢 NotReady 等）後重新登入一次。"""
        try:
            self._api.logout()
        except Exception:
            pass
        try:
            self._api.login(
                api_key=os.environ["SJ_API_KEY"].strip(),
                secret_key=os.environ["SJ_SEC_KEY"].strip(),
            )
            return True
        except Exception:
            return False

    def _update_subscriptions(self, now_dt):
        import shioaji as sj

        # 2026-12-23 夜盤中斷根因：MDC 會話 NotReady 後無重連，fetch 每分鐘拋例外、
        # 心跳照刷但永遠評估失敗。這裡在 contracts 查詢失敗時重登一次再試。
        try:
            self._catalog.update(monthly_txf(self._api.contracts.futures("TXF")))
        except Exception:
            if not self._relogin():
                raise
            self._catalog.update(monthly_txf(self._api.contracts.futures("TXF")))
        candidates = active_months([item[0] for item in self._catalog.values()], "TXF", now_dt)
        wanted = {c.code for c in candidates}
        for code in self._subscribed - wanted:
            try:
                self._api.unsubscribe(self._catalog[code][1], quote_type=sj.QuoteType.BidAsk, version=sj.QuoteVersion.v1)
                self._subscribed.discard(code)
            except Exception as exc:
                print(f"TXF unsubscribe {code}: {type(exc).__name__}", file=sys.stderr)
        for c in candidates:
            code = c.code
            with self._book_lock:
                b = self._txf_latest.get(code)
            last = self._last_resub.get(code)
            if (last and (now_dt - last).total_seconds() <= BID_STALE_SEC
                    or code in self._subscribed and b and (now_dt - b.ts).total_seconds() <= BID_STALE_SEC):
                continue
            self._last_resub[code] = now_dt
            try:
                self._api.subscribe(self._catalog[code][1], quote_type=sj.QuoteType.BidAsk, version=sj.QuoteVersion.v1)
                self._subscribed.add(code)
            except Exception as exc:
                print(f"TXF subscribe {code}: {type(exc).__name__}", file=sys.stderr)
        return candidates

    def _fx_now(self):
        today = datetime.now(TAIPEI).date()
        if self._fx_attempted != today:
            self._fx_attempted = today
            try:
                self._fx_daily = load_fx_daily()
            except RuntimeError:
                pass
        if self._fx_daily is None or not len(self._fx_daily):
            return None
        try:
            return float(self._fx_daily.iloc[-1])
        except Exception:
            return None

    def _fetch_twn(self) -> dict:
        """富台指即時價：優先 MDC 橋接，過期/缺檔才回退 yfinance。"""
        if MDC_QUOTE_JSON.exists():
            try:
                q = json.loads(MDC_QUOTE_JSON.read_text(encoding="utf-8"))
                q_ts = datetime.fromisoformat(q["ts"])
                q_ts = q_ts.replace(tzinfo=TAIPEI) if q_ts.tzinfo is None else q_ts
                age = (datetime.now(TAIPEI) - q_ts).total_seconds()
                if 0 <= age < MDC_STALE_SEC and q.get("price"):
                    return {
                        "twn_sym": q.get("sym"),
                        "twn_price": float(q["price"]),
                        "mdc": True,
                        "bid": q.get("bid"),
                        "ask": q.get("ask"),
                    }
            except Exception:
                pass
        import yfinance as yf

        for sym in _TWN_FALLBACK_SYMS:
            try:
                h = yf.Ticker(sym).history(period="1d", interval="1m", timeout=15)
                if len(h):
                    return {"twn_sym": sym, "twn_price": float(h.Close.iloc[-1]), "mdc": False}
            except Exception:
                continue
        return {}
