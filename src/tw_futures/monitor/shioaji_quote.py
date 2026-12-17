"""永豐報價源：TXF 用 Shioaji bid/ask、TWN 用 MDC 橋接（yfinance 回退）、FX 用 FinMind。

把 monitor_spread.py 的「看盤」邏輯抽到這裡，監控主程式只透過 QuoteSource 介面取價。
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd

from .quote_source import Quote, QuoteSource

# 與 monitor_spread.py 一致的常數
BID_STALE_SEC = 60          # TXF bid/ask 停滯秒數 → 重新訂閱
MDC_STALE_SEC = 60          # quote.json 過期秒數 → yfinance 回退
FX_CACHE = Path("data/sgx/usdtwd_daily.csv")

# MDC 橋接檔（spf-twn/twn_quote.py 寫入）；預設 workspace/spf-twn/quote.json
MDC_QUOTE_JSON = Path(
    os.environ.get("MDC_QUOTE_JSON")
    or str(Path(__file__).resolve().parents[3] / "spf-twn" / "quote.json")
)

# yfinance 富台指近月符號（MDC 缺檔/過期時回退）
_TWN_FALLBACK_SYMS = ["TWN-Z26.SI", "TWN-X26.SI", "TWN-H27.SI", "TWN-F27.SI"]


class ShioajiMdcQuoteSource(QuoteSource):
    """永豐：Shioaji（TXF）＋ MDC 橋接（TWN）＋ FinMind（FX）。"""

    def __init__(self) -> None:
        self._api = None
        self._txf = None
        self._txf_latest: dict = {}
        self._fx_daily = None
        self._last_resub: dict = {"ts": None}

    # ------------------------------------------------------------------ 啟動
    def start(self) -> None:
        import shioaji as sj

        api = sj.Shioaji()
        api.login(
            api_key=os.environ["SJ_API_KEY"].strip(),
            secret_key=os.environ["SJ_SEC_KEY"].strip(),
        )
        self._api = api

        # 近月契約：跳過已到期/當日已交割（換月日夜盤自動換次月）
        cands = api.contracts.futures("TXF")
        now = pd.Timestamp.now()
        txf = None
        for c in cands:
            ltd = pd.Timestamp(getattr(c, "last_trading_date", pd.NaT))
            if pd.isna(ltd):
                txf = c
                break
            if ltd > now.normalize() or (ltd == now.normalize() and now.hour < 14):
                txf = c
                break
        self._txf = txf or cands[0]

        @api.on_bidask_fop_v1()
        def on_fop(bidask):
            if bidask.code == self._txf.code and len(bidask.bid_price) and bidask.bid_price[0]:
                self._txf_latest["bid"] = float(bidask.bid_price[0])
                self._txf_latest["ask"] = float(bidask.ask_price[0])
                self._txf_latest["ts"] = datetime.now().isoformat(timespec="seconds")

        api.subscribe(self._txf, quote_type=sj.QuoteType.BidAsk)
        time.sleep(3)

        self._fx_daily = self._load_fx()

    # ------------------------------------------------------------------ 抓價
    def fetch(self) -> Quote:
        twn = self._fetch_twn()
        fx_now = self._fx_now()
        now_dt = datetime.now()
        now = now_dt.isoformat(timespec="seconds")

        self._resubscribe_if_stale(now_dt)

        return Quote(
            txf_bid=self._txf_latest.get("bid"),
            txf_ask=self._txf_latest.get("ask"),
            txf_code=self._txf.code if self._txf else None,
            twn_sym=twn.get("twn_sym"),
            twn_price=twn.get("twn_price"),
            twn_mdc=bool(twn.get("mdc")),
            fx_usdtwd=fx_now,
            ts=now,
        )

    def close(self) -> None:
        if self._api is not None:
            try:
                self._api.logout()
            except Exception:
                pass
            self._api = None

    # ------------------------------------------------------------------ 內部
    def _resubscribe_if_stale(self, now_dt: datetime) -> None:
        """bid/ask 停滯偵測 + 自動重新訂閱（Shioaji 斷線後 callback 不再更新）。"""
        hb_ts = self._txf_latest.get("ts")
        if hb_ts:
            try:
                age = (now_dt - datetime.fromisoformat(hb_ts)).total_seconds()
            except Exception:
                age = 0.0
        else:
            age = BID_STALE_SEC + 1
        if age > BID_STALE_SEC and (
            self._last_resub["ts"] is None
            or (now_dt - self._last_resub["ts"]).total_seconds() > BID_STALE_SEC
        ):
            import shioaji as sj

            try:
                self._api.subscribe(self._txf, quote_type=sj.QuoteType.BidAsk)
                self._last_resub["ts"] = now_dt
                print(f"[{now_dt.isoformat(timespec='seconds')}] bid/ask 停滯 {age:.0f}s，已重新訂閱", file=sys.stderr)
            except Exception as exc:  # pragma: no cover - 需真實環境
                print(f"[{now_dt.isoformat(timespec='seconds')}] resubscribe 失敗：{type(exc).__name__}: {exc}", file=sys.stderr)

    def _fx_now(self):
        if self._fx_daily is None or not len(self._fx_daily):
            return None
        try:
            return float(self._fx_daily.iloc[-1])
        except Exception:
            return None

    def _load_fx(self):
        """USD/TWD 日資料（FinMind 台銀即期中價），有近期快取就用；失敗回退舊快取。"""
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
            from tw_futures.data.fx import fetch_usd_twd

            fx = fetch_usd_twd(40)
            if len(fx):
                FX_CACHE.parent.mkdir(parents=True, exist_ok=True)
                fx.to_csv(FX_CACHE)
                return fx
        except Exception as exc:
            print(f"[fx] FinMind 失敗，回退快取：{type(exc).__name__}: {exc}", file=sys.stderr)
        if cached is not None and len(cached):
            return cached
        raise RuntimeError("USD/TWD 匯率無快取且 FinMind 抓取失敗")

    def _fetch_twn(self) -> dict:
        """富台指即時價：優先 MDC 橋接，過期/缺檔才回退 yfinance。"""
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
