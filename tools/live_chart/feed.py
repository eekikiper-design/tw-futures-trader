#!/usr/bin/env python3
"""即時行情 → 1 分 K 棒（資料源可替換）。

用途：把「行情源」與「K 線」解耦。任何來源只要吐出 bars，圖表都不用改。

用法：
    python tools/live_chart/feed.py --symbol MTWN-Z26.SI
    python tools/live_chart/feed.py --symbol TWN-Z26.SI --symbol MTWN-Z26.SI --interval 20
    python tools/live_chart/feed.py --symbol TXF --source csv --csv data/intraday/TXF_1min.csv --once

輸出（不進 git）：
    data/live/{symbol}_1m.json    給 server / 前端讀
    data/live/{symbol}_1m.csv     append-only，供事後對照

資料源：
    yahoo    Yahoo Finance chart API（延遲，免憑證）— 現在就能跑
    csv      既有 CSV（回放/離線）— 用來驗證管線
    shioaji  永豐 Shioaji（需 API Key）— 未設定時會明確報錯
    spf      永豐期貨 MDC（需 host/user/pwd）— 未設定時會明確報錯
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Iterable, List, Optional

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "data" / "live"
UA = {"User-Agent": "Mozilla/5.0 (tw-futures-trader live_chart)"}


# ---------------------------------------------------------------- sources
class Source:
    name = "base"

    def fetch(self, symbol: str) -> List[dict]:
        raise NotImplementedError


class YahooSource(Source):
    """Yahoo Finance chart API：免憑證，SGX 期貨為延遲報價。"""

    name = "yahoo"

    def fetch(self, symbol: str) -> List[dict]:
        url = (
            "https://query1.finance.yahoo.com/v8/finance/chart/"
            f"{urllib.parse.quote(symbol)}?interval=1m&range=1d"
        )
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=20) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        result = (payload.get("chart") or {}).get("result") or []
        if not result:
            return []
        node = result[0]
        stamps = node.get("timestamp") or []
        quote = (node.get("indicators") or {}).get("quote") or [{}]
        q = quote[0]
        bars: List[dict] = []
        for i, ts in enumerate(stamps):
            try:
                o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
            except (KeyError, IndexError):
                continue
            if None in (o, h, l, c):
                continue
            vol = (q.get("volume") or [None] * len(stamps))[i] or 0
            bars.append(
                {
                    "time": int(ts),
                    "open": round(float(o), 4),
                    "high": round(float(h), 4),
                    "low": round(float(l), 4),
                    "close": round(float(c), 4),
                    "volume": float(vol),
                }
            )
        return bars


class CsvSource(Source):
    """讀既有 CSV（time/ts/date + 至少 close；缺 OHLC 時用 close 補），取最後 N 根。"""

    name = "csv"

    def __init__(self, path: Path, limit: int = 600):
        self.path = path
        self.limit = limit

    @staticmethod
    def _epoch(raw: str) -> int:
        text = raw.strip().replace("/", "-").replace("T", " ").split("+")[0].strip()
        for fmt, width in (("%Y-%m-%d %H:%M:%S", 19), ("%Y-%m-%d %H:%M", 16), ("%Y-%m-%d", 10)):
            try:
                return int(time.mktime(time.strptime(text[:width], fmt)))
            except ValueError:
                continue
        raise ValueError(raw)

    def fetch(self, symbol: str) -> List[dict]:
        rows: List[dict] = []
        with self.path.open(encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                tcol = next((c for c in ("time", "ts", "date", "datetime") if c in row), None)
                if not tcol or not row.get(tcol):
                    continue
                try:
                    epoch = self._epoch(row[tcol])
                    close = float(row["close"])
                except (ValueError, KeyError, TypeError):
                    continue
                rows.append(
                    {
                        "time": epoch,
                        "open": float(row.get("open") or close),
                        "high": float(row.get("high") or close),
                        "low": float(row.get("low") or close),
                        "close": close,
                        "volume": float(row.get("volume") or 0),
                    }
                )
        return rows[-self.limit :]


class ShioajiSource(Source):
    name = "shioaji"

    def fetch(self, symbol: str) -> List[dict]:
        try:
            import shioaji as sj  # noqa: F401
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("尚未安裝 shioaji（pip install shioaji）") from exc
        raise RuntimeError(
            "Shioaji adapter 尚未實作：需要 SJ_API_KEY / SJ_SEC_KEY 才能登入。\n"
            "  下一步：在 .env 設定金鑰後，把『登入 → api.kbars → bars』補在這個方法裡。"
        )


class SpfMdcSource(Source):
    name = "spf"

    def fetch(self, symbol: str) -> List[dict]:
        raise RuntimeError(
            "SPF MDC adapter 尚未接通：需要永豐期貨提供的 host / user / pwd。\n"
            "  下一步：參考 workspace 的 spf-twn（twn_quote.py）先驗證登入與訂閱，"
            "再把 MdcQuotation 事件累積成 1 分 K。"
        )


def make_source(kind: str, args: argparse.Namespace) -> Source:
    if kind == "yahoo":
        return YahooSource()
    if kind == "csv":
        path = Path(args.csv or "data/intraday/TXF_1min.csv")
        if not path.is_absolute():
            path = ROOT / path
        if not path.exists():
            raise SystemExit(f"CSV 不存在：{path}")
        return CsvSource(path)
    if kind == "shioaji":
        return ShioajiSource()
    if kind == "spf":
        return SpfMdcSource()
    raise SystemExit(f"未知資料源：{kind}")


# ---------------------------------------------------------------- storage
def _paths(symbol: str) -> tuple[Path, Path]:
    safe = symbol.replace("/", "_").replace("\\", "_")
    return OUT_DIR / f"{safe}_1m.json", OUT_DIR / f"{safe}_1m.csv"


def load_bars(json_path: Path) -> List[dict]:
    try:
        payload = json.loads(json_path.read_text(encoding="utf-8"))
        return payload.get("bars", [])
    except (OSError, json.JSONDecodeError):
        return []


def merge(old: List[dict], new: Iterable[dict], limit: int) -> List[dict]:
    table = {b["time"]: b for b in old}
    for b in new:
        table[b["time"]] = b
    return [table[t] for t in sorted(table)][-limit:]


def write_json(path: Path, symbol: str, source: str, bars: List[dict]) -> None:
    payload = {
        "symbol": symbol,
        "source": source,
        "updated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "updated_epoch": int(time.time()),
        "delay_note": "Yahoo 為延遲報價；非交易決策依據" if source == "yahoo" else "",
        "count": len(bars),
        "bars": bars,
    }
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def append_csv(path: Path, bars: List[dict], last_ts: int) -> int:
    new = [b for b in bars if b["time"] > last_ts]
    if not new:
        return last_ts
    fresh = not path.exists()
    with path.open("a", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        if fresh:
            writer.writerow(["time", "open", "high", "low", "close", "volume"])
        for b in new:
            writer.writerow(
                [b["time"], b["open"], b["high"], b["low"], b["close"], b["volume"]]
            )
    return new[-1]["time"]


def last_csv_ts(path: Path) -> int:
    if not path.exists():
        return 0
    last = 0
    with path.open(encoding="utf-8") as fh:
        for row in csv.reader(fh):
            try:
                last = max(last, int(row[0]))
            except (ValueError, IndexError):
                continue
    return last


# ---------------------------------------------------------------- main loop
def run_once(source: Source, symbols: List[str], limit: int) -> None:
    for symbol in symbols:
        try:
            fetched = source.fetch(symbol)
        except Exception as exc:  # noqa: BLE001 - 資料源錯誤要能看見
            print(f"[{time.strftime('%H:%M:%S')}] {symbol} 取價失敗：{exc}", flush=True)
            continue
        json_path, csv_path = _paths(symbol)
        if not fetched:
            print(f"[{time.strftime('%H:%M:%S')}] {symbol} 回傳 0 根，保留舊資料（前端會顯示停滯）", flush=True)
            continue
        bars = merge(load_bars(json_path), fetched, limit)
        write_json(json_path, symbol, source.name, bars)
        last = append_csv(csv_path, bars, last_csv_ts(csv_path))
        newest = bars[-1] if bars else {}
        print(
            f"[{time.strftime('%H:%M:%S')}] {symbol:16} {source.name:7} "
            f"bars={len(bars):4d} last={newest.get('close')} ts={newest.get('time')} "
            f"(csv up to {last})",
            flush=True,
        )


def main() -> int:
    ap = argparse.ArgumentParser(description="即時行情 → 1 分 K 棒")
    ap.add_argument("--symbol", action="append", required=True, help="可重複指定")
    ap.add_argument("--source", default="yahoo", choices=["yahoo", "csv", "shioaji", "spf"])
    ap.add_argument("--csv", help="--source csv 時要讀的檔案")
    ap.add_argument("--interval", type=int, default=20, help="輪詢秒數")
    ap.add_argument("--max-bars", type=int, default=600)
    ap.add_argument("--once", action="store_true", help="只跑一次（測試用）")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    source = make_source(args.source, args)
    print(f"source={source.name} symbols={args.symbol} interval={args.interval}s out={OUT_DIR}")

    while True:
        run_once(source, args.symbol, args.max_bars)
        if args.once:
            return 0
        time.sleep(max(5, args.interval))


if __name__ == "__main__":
    sys.exit(main())
