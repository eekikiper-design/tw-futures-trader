"""期交所費率載入（接 data/reference/fee_schedule.csv）。"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

import pandas as pd


def load_fee_schedule(path: str | Path = "data/reference/fee_schedule.csv") -> Dict[str, Dict[str, float]]:
    p = Path(path)
    if not p.exists():
        return {}
    frame = pd.read_csv(p)
    out: Dict[str, Dict[str, float]] = {}
    for _, row in frame.iterrows():
        code = str(row.get("Contract", "")).strip()
        if not code:
            continue
        out[code] = {
            "transaction_fee": float(row.get("transaction_fee", 0) or 0),
            "clearing_fee": float(row.get("clearing_fee", 0) or 0),
            "settlement_fee": float(row.get("settlement_fee", 0) or 0),
            "transaction_tax_rate": float(row.get("transaction_tax_rate", 0) or 0),
        }
    return out


def contract_fees(code: str, path: str | Path = "data/reference/fee_schedule.csv") -> Optional[Dict[str, float]]:
    return load_fee_schedule(path).get(code.strip())


def per_side_fee_twd(code: str, notional: float, broker_commission: float, path: str | Path = "data/reference/fee_schedule.csv") -> Dict[str, float]:
    fees = contract_fees(code, path) or {}
    exchange = float(fees.get("transaction_fee", 0)) + float(fees.get("clearing_fee", 0))
    tax_rate = float(fees.get("transaction_tax_rate", 0.00002))
    tax = notional * tax_rate
    return {
        "broker_commission_twd": float(broker_commission),
        "exchange_clearing_twd": round(exchange, 2),
        "tax_twd": round(tax, 2),
        "delivery_fee_twd": float(fees.get("settlement_fee", 0)),
    }
