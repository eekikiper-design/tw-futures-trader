"""部位帳務（回測與模擬/實盤共用）。

只做一件事：把一筆 Fill 套用到 positions，回傳「本次平倉實現的毛損益」。
手續費與交易稅由呼叫端另行累計，避免重複計算。
"""

from __future__ import annotations

from typing import Dict

from ..contracts import ContractSpec
from ..models import Fill, Position, Side


def apply_fill(
    positions: Dict[str, Position], spec: ContractSpec, fill: Fill
) -> float:
    pos = positions.get(spec.underlying)
    if pos is None:
        pos = Position(symbol=spec.underlying, multiplier=spec.multiplier)
        setattr(pos, "margin_rate", spec.margin_rate)
        positions[spec.underlying] = pos

    signed = fill.qty if fill.side is Side.BUY else -fill.qty
    realized = 0.0

    if pos.qty == 0:
        pos.qty = signed
        pos.avg_price = fill.price
        pos.opened_ts = fill.ts
        pos.entry_fees = fill.fee
        pos.entry_tax = fill.tax
        pos.multiplier = spec.multiplier
        return realized

    if (pos.qty > 0) == (signed > 0):
        # 同方向加碼
        total_qty = abs(pos.qty) + abs(signed)
        pos.avg_price = (
            pos.avg_price * abs(pos.qty) + fill.price * abs(signed)
        ) / total_qty
        pos.qty += signed
        pos.entry_fees += fill.fee
        pos.entry_tax += fill.tax
        return realized

    # 平倉（部分或全部）
    close_qty = min(abs(pos.qty), abs(signed))
    sign = 1 if pos.qty > 0 else -1
    realized = (fill.price - pos.avg_price) * close_qty * sign * pos.multiplier
    pos.qty += signed

    if pos.qty == 0:
        pos.avg_price = 0.0
        pos.opened_ts = None
        pos.stop_price = None
        pos.take_profit_price = None
        pos.entry_fees = 0.0
        pos.entry_tax = 0.0
    elif (pos.qty > 0) != (sign > 0):
        # 反向翻倉
        pos.avg_price = fill.price
        pos.opened_ts = fill.ts
        pos.entry_fees = fill.fee
        pos.entry_tax = fill.tax
    else:
        remaining_fraction = abs(pos.qty) / (close_qty + abs(pos.qty))
        pos.entry_fees *= remaining_fraction
        pos.entry_tax *= remaining_fraction

    return realized
