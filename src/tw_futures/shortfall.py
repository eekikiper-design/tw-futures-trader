"""Implementation Shortfall 量測框架。"""

from __future__ import annotations

from typing import List, Optional


def side_sign(side: str) -> int:
    return 1 if side.upper() == "BUY" else (-1 if side.upper() == "SELL" else 0)


def shortfall_twd(side: str, qty: int, ref_price: float, fill_price: float, multiplier: float, fees_twd: float = 0.0) -> float:
    sign = side_sign(side)
    return (fill_price - ref_price) * sign * qty * multiplier + fees_twd


def shortfall_bps(side: str, qty: int, ref_price: float, fill_price: float, multiplier: float, fees_twd: float = 0.0) -> Optional[float]:
    notional = ref_price * qty * multiplier
    if notional == 0:
        return None
    return shortfall_twd(side, qty, ref_price, fill_price, multiplier, fees_twd) / notional * 10000


def simulate_fill(side: str, ref_price: float, tick: float, slippage_ticks: float = 1.0, impact_bps: float = 0.0, fee_twd: float = 0.0) -> dict:
    sign = side_sign(side)
    price = ref_price + sign * (slippage_ticks * tick + ref_price * impact_bps / 10000)
    return {"ref_price": ref_price, "fill_price": round(price, 4), "slippage_twd": round(slippage_ticks * tick, 4), "impact_twd": round(ref_price * impact_bps / 10000, 4), "fee_twd": fee_twd}


def scenario_table(ref_price: float, tick: float, multiplier: float, qty: int, side: str, fee_twd: float = 0.0) -> List[dict]:
    rows = []
    for slip in (0, 1, 2, 3):
        for impact in (0, 5, 10):
            sim = simulate_fill(side, ref_price, tick, slip, impact, fee_twd)
            bps = shortfall_bps(side, qty, ref_price, sim["fill_price"], multiplier, fee_twd)
            twd = shortfall_twd(side, qty, ref_price, sim["fill_price"], multiplier, fee_twd)
            rows.append({"slippage_ticks": slip, "impact_bps": impact, "fill_price": sim["fill_price"], "shortfall_twd": round(twd, 2), "shortfall_bps": round(bps, 2) if bps is not None else None})
    return rows
