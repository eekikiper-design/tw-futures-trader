#!/usr/bin/env python3
"""三商品多檔回放：比較「全微型 18 MTWN」vs「混合 1 TWN + 8 MTWN」的整組成交率與滑價。

成交模型＝成交優先、吃多檔：從最佳檔位往下吃，直到補滿目標口數；吃不完算部分成交。
只比較「海外側」兩腿（TXF 只有 1 口、通常夠深，不是瓶頸）。
讀 raw archive（不是 projection，因為 projection 的 MDC 腿會因 source_ts 未解碼而為 null；
此回放只關心委託簿多檔量，用 observation 的 books 對齊各腿最新報價）。

用法：
  .venv\\Scripts\\python.exe scripts/replay_multi_leg.py <raw.jsonl>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

QTY_TXF = 1
QTY_ALL_MICRO = 18      # 全微型：18 口 MTWN
QTY_MIXED = (1, 8)      # 混合：1 口 TWN + 8 口 MTWN（= 18 微等效）


def code_month(code):
    if code.startswith("TXF"):
        letters = "ABCDEFGHIJKL"
        return f"{2020 + int(code[4]):04d}{letters.index(code[3]) + 1:02d}"
    yymm = code.rsplit(".", 1)[-1]
    return f"20{yymm[:2]}{yymm[2:]}"


def walk_book(levels, qty):
    """levels: [[price, size], ...] 最佳優先。回傳 (filled, vwap)。吃多檔、不足算部分成交。"""
    filled = 0
    cost = 0.0
    for price, size in levels:
        if filled >= qty:
            break
        take = min(size, qty - filled)
        filled += take
        cost += price * take
    vwap = cost / filled if filled else None
    return filled, vwap


def fill_overseas(books, qty_by_code, side):
    """海外側成交：books={code:{bids,asks}}，side='buy'(吃 ask) 或 'sell'(吃 bid)。"""
    filled_total = 0
    cost_total = 0.0
    best_total = 0.0
    for code, qty in qty_by_code.items():
        book = books.get(code)
        if book is None:
            return None  # 缺腿
        levels = book["asks"] if side == "buy" else book["bids"]
        if not levels:
            return None
        filled, vwap = walk_book(levels, qty)
        if vwap is None:
            return None
        filled_total += filled
        cost_total += vwap * filled
        best_total += levels[0][0] * filled
    required = sum(qty_by_code.values())
    ratio = filled_total / required
    vwap = cost_total / filled_total if filled_total else None
    best = best_total / filled_total if filled_total else None
    slip_bp = (vwap - best) / best * 1e4 if (vwap and best) else None
    return {"filled": filled_total, "required": required, "ratio": ratio,
            "vwap": vwap, "slippage_bp": slip_bp}


def run(path: Path) -> int:
    latest = {}          # code -> {bids, asks}
    all_micro = []       # (ratio, meta) per frame
    mixed = []           # (ratio, meta) per frame
    frames = 0

    # 直接讀 raw JSONL（不跑 iter_archive 的 seq 嚴格驗證：採集器有 callback 併發，
    # seq 可能重複，但 fill model 只在乎 quote levels 與 observation books）。
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            if rec["kind"] == "quote":
                levels = rec["levels"]
                if levels["bids"] and levels["asks"]:
                    latest[rec["code"]] = {"bids": levels["bids"], "asks": levels["asks"]}
            elif rec["kind"] == "observation":
                books = rec["books"]
                books_now = {}
                for code, seq in books.items():
                    if seq is not None:
                        books_now[code] = latest.get(code)
                txf_codes = [c for c in books_now if c.startswith("TXF")]
                if not txf_codes:
                    continue
                txf_near = min(txf_codes)
                month = code_month(txf_near)
                mtwn = next((c for c in books_now if c.startswith("MTWN")
                             and code_month(c) == month), None)
                twn = next((c for c in books_now if c.startswith("TWN")
                            and code_month(c) == month), None)
                if mtwn is None:
                    continue
                for side in ("buy", "sell"):
                    m1 = fill_overseas(books_now, {mtwn: QTY_ALL_MICRO}, side)
                    if m1 is not None:
                        all_micro.append(m1)
                    m2 = fill_overseas(books_now, {twn: QTY_MIXED[0], mtwn: QTY_MIXED[1]}, side) \
                        if twn is not None else None
                    if m2 is not None:
                        mixed.append(m2)
                        frames += 1

    print(f"frames={frames}")
    for name, rows in (("全微型 18 MTWN", all_micro), ("混合 1 TWN + 8 MTWN", mixed)):
        if not rows:
            print(f"{name}: 無資料")
            continue
        full = sum(1 for m in rows if m["ratio"] >= 1.0)
        avg_fill = sum(m["ratio"] for m in rows) / len(rows)
        sl = [m["slippage_bp"] for m in rows if m["slippage_bp"] is not None]
        avg_slip = sum(sl) / len(sl) if sl else None
        slip_txt = f" 平均滑價={avg_slip:+.2f}bp" if avg_slip is not None else ""
        print(f"{name}: 完整成交率={full}/{len(rows)} ({full/len(rows):.1%}) 平均填充率={avg_fill:.1%}{slip_txt}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="三商品多檔回放（全微型 vs 混合）")
    ap.add_argument("raw", help="raw archive JSONL 路徑")
    args = ap.parse_args(argv)
    return run(Path(args.raw))


if __name__ == "__main__":
    raise SystemExit(main())
