"""保證金口數邏輯（LIVE 專用，與 PAPER 分開）。

- PAPER：固定最小規模 1 TXF : 1 TWN + 8 MTWN（假設保證金充足）。
- LIVE：依「可用保證金 + 安全緩衝」動態決定可建倉單位數，再拆分 TWN + MTWN 混合。

每契約保證金（TWD）以券商/交易所公告為準（官方 2026-12-22 查證，會變動，可覆寫）：
- TXF 台指期 原始 70.1 萬／口（TAIFEX 2026/08/12 生效）
- TWN 富台指（大）US$12,210 × FX ≈ 40.4 萬／口（SGX 2026/12/21 生效）
- MTWN 富台指（微）US$1,210 × FX ≈ 4.0 萬／口（SGX 2026/12/21 生效）

安全緩衝（safety_buffer）：契約保證金的百分比；回測壓力模擬 35% 為不觸發強平下限，
規劃安全水位採 50%（可設定）。
"""

from __future__ import annotations

from dataclasses import dataclass

# 混合拆分：每單位 = 1 TXF : 1 TWN + 8 MTWN（= 18 微等效）
MIXED_TWN = 1
MIXED_MTWN = 8


@dataclass(frozen=True)
class SizingResult:
    units: int            # 可建倉的 TXF 單位數
    txf_qty: int
    twn_qty: int
    mtwn_qty: int
    unit_margin: float    # 每單位保證金（含緩衝，TWD）
    used_margin: float    # 總占用保證金（含緩衝，TWD）


def unit_margin(txf_margin: float, twn_margin: float, mtwn_margin: float,
                safety_buffer: float = 0.5) -> float:
    """一單位（1 TXF + 1 TWN + 8 MTWN）所需保證金（TWD，含安全緩衝）。"""
    base = txf_margin + MIXED_TWN * twn_margin + MIXED_MTWN * mtwn_margin
    return base * (1 + safety_buffer)


def size_position(available_margin: float, txf_margin: float = 701_000,
                  twn_margin: float = 404_517, mtwn_margin: float = 40_087,
                  safety_buffer: float = 0.5) -> SizingResult:
    """依可用保證金＋安全緩衝，算可建倉最大單位數並拆分 TWN+MTWN 混合。"""
    um = unit_margin(txf_margin, twn_margin, mtwn_margin, safety_buffer)
    units = int(available_margin // um) if um > 0 else 0
    return SizingResult(
        units=units, txf_qty=units, twn_qty=units * MIXED_TWN,
        mtwn_qty=units * MIXED_MTWN, unit_margin=um, used_margin=units * um,
    )
