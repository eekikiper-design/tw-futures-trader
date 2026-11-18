"""VCP 訊號 → 個股期貨口數 sizing。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional


def load_margin_rates(path: str = "data/margin/stock_margining.csv") -> dict[str, float]:
    import pandas as pd
    p = Path(path)
    if not p.exists():
        return {}
    df = pd.read_csv(p, dtype={"underlying_code": str})
    return {str(r.underlying_code): float(r.initial_rate) for r in df.itertuples()}


def size_contracts(entry: float, stop: float, equity: float, risk_pct: float = 0.005, multiplier: float = 2000, margin_rate: float = 0.135, leverage: float = 2.5) -> dict:
    risk_per_share = entry - stop
    if risk_per_share <= 0 or equity <= 0:
        return {"contracts": 0, "reason": "risk<=0"}
    desired_shares = equity * risk_pct / risk_per_share
    contracts = int(desired_shares // multiplier)
    notional_per = multiplier * entry
    max_contracts = int((equity * leverage) // notional_per) if notional_per > 0 else 0
    contracts = min(contracts, max_contracts)
    margin_used = contracts * notional_per * margin_rate
    return {
        "contracts": contracts,
        "notional_per_contract": round(notional_per, 0),
        "notional_total": round(contracts * notional_per, 0),
        "margin_used": round(margin_used, 0),
        "margin_ok": margin_used <= equity,
        "leverage_used": round(contracts * notional_per / equity, 3) if equity > 0 else 0,
    }


def demo() -> None:
    margin = load_margin_rates()
    cases = [
        ("2330", 2400.0, 2_000_000, 0.005),
        ("2330", 2400.0, 20_000_000, 0.005),
        ("2317", 220.0, 2_000_000, 0.005),
    ]
    for sym, px, eq, rp in cases:
        stop = px * 0.95
        mr = margin.get(sym, 0.135)
        s = size_contracts(px, stop, eq, rp, margin_rate=mr)
        print(f"{sym} price={px} equity={eq:,.0f} risk={rp:.1%} margin={mr:.1%}: {s}")
