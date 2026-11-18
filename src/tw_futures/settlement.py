"""最後結算價載入與換月/對帳檢查（接 final_settlement_price_ssf.csv）。"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional, Tuple

import pandas as pd


def load_final_settlement(path: str | Path = "data/reference/final_settlement_price_ssf.csv") -> Dict[Tuple[str, str], float]:
    p = Path(path)
    if not p.exists():
        return {}
    frame = pd.read_csv(p)
    out: Dict[Tuple[str, str], float] = {}
    for _, row in frame.iterrows():
        contract = str(row.get("contract", "")).strip()
        ym = str(row.get("delivery_month", "")).strip()
        price = row.get("settlement_price")
        if not contract or not ym or pd.isna(price):
            continue
        out[(contract, ym)] = float(price)
    return out


def settlement_price(contract: str, delivery_month: str, path: str | Path = "data/reference/final_settlement_price_ssf.csv") -> Optional[float]:
    return load_final_settlement(path).get((contract.strip(), str(delivery_month).strip()))


def check_continuous(continuous_dir: str | Path = "data/taifex/continuous", settlement_path: str | Path = "data/reference/final_settlement_price_ssf.csv", tolerance: float = 0.005) -> Tuple[pd.DataFrame, Dict[str, object]]:
    settle = load_final_settlement(settlement_path)
    rows = []
    base = Path(continuous_dir)
    for path in sorted(base.glob("*.csv")):
        df = pd.read_csv(path, parse_dates=["date", "expiry"])
        if "contract" not in df.columns or "expiry" not in df.columns:
            continue
        for _, g in df.groupby("expiry"):
            last = g.iloc[-1]
            contract = str(last.get("contract", "")).strip()
            ym = last["expiry"].strftime("%Y%m")
            expected = settle.get((contract, ym))
            if expected is None:
                continue
            close = float(last.get("close", 0))
            diff = close - expected
            rel = diff / expected if expected else 0.0
            rows.append({"symbol": path.stem, "contract": contract, "delivery_month": ym, "close": close, "settlement": expected, "diff": round(diff, 4), "rel": round(rel, 6), "ok": abs(rel) <= tolerance})
    frame = pd.DataFrame(rows)
    if frame.empty:
        summary = {"checked": 0, "matched": 0, "mismatched": 0, "coverage": 0.0}
    else:
        summary = {"checked": int(len(frame)), "matched": int(frame.ok.sum()), "mismatched": int((~frame.ok).sum()), "coverage": float(len(frame))}
    return frame, summary
