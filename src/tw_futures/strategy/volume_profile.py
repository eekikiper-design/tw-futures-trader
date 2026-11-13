"""Volume Profile / Market Profile 基礎計算（PBD Phase 1）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional, Sequence, Tuple

from ..models import Bar


@dataclass(frozen=True)
class VolumeProfile:
    """一段價格區間的成交量分佈摘要。"""

    poc: float          # Point of Control（成交量最大價位）
    vah: float          # Value Area High（70% 成交量區上緣）
    val: float          # Value Area Low（70% 成交量區下緣）
    total_volume: float
    bin_size: float
    low: float
    high: float

    @property
    def mid(self) -> float:
        return (self.vah + self.val) / 2.0

    def contains(self, price: float) -> bool:
        return self.val <= price <= self.vah


def build_volume_profile(
    bars: Sequence[Bar],
    bin_size: Optional[float] = None,
    value_area_pct: float = 0.70,
    bins: int = 50,
) -> Optional[VolumeProfile]:
    """用 K 棒近似 Volume Profile。

    Phase 1 假設：每根 K 棒的成交量平均分布在 low~high 的價格區間。
    這不是 tick-by-tick 的精確 VP，但對「價值區 / POC 位置」的粗略判斷足夠；
    之後可改用 Shioaji tick 提升精度。

    Args:
        bars: 已完成的 K 棒（建議 15 分 K）。
        bin_size: 價格分箱大小；None 時用 (high-low)/bins。
        value_area_pct: 價值區百分比，PBD 常用 70%。
        bins: 預設分箱數（bin_size=None 時使用）。
    """
    if not bars:
        return None

    lows = min(float(bar.low) for bar in bars)
    highs = max(float(bar.high) for bar in bars)
    if highs <= lows:
        return None

    span = highs - lows
    if bin_size is None or bin_size <= 0:
        bin_size = span / max(int(bins), 1)
    if bin_size <= 0:
        return None

    n_bins = max(1, int((span / bin_size) + 0.9999))
    volumes = [0.0] * n_bins
    total = 0.0

    for bar in bars:
        volume = float(bar.volume or 0.0)
        if volume <= 0:
            continue
        total += volume
        bar_low, bar_high = float(bar.low), float(bar.high)

        if bar_high <= bar_low:
            index = min(n_bins - 1, max(0, int((bar_high - lows) / bin_size)))
            volumes[index] += volume
            continue

        start = min(n_bins - 1, max(0, int((bar_low - lows) / bin_size)))
        end = min(n_bins - 1, max(start, int((bar_high - lows) / bin_size)))
        bucket_count = end - start + 1
        per_bucket = volume / bucket_count
        for index in range(start, end + 1):
            volumes[index] += per_bucket

    if total <= 0:
        return None

    poc_index = max(range(n_bins), key=lambda i: volumes[i])
    order = sorted(range(n_bins), key=lambda i: volumes[i], reverse=True)
    selected = []
    cumulative = 0.0
    target = total * max(0.0, min(float(value_area_pct), 1.0))
    for index in order:
        selected.append(index)
        cumulative += volumes[index]
        if cumulative >= target:
            break

    selected_low = min(selected)
    selected_high = max(selected)
    val = lows + selected_low * bin_size
    vah = lows + (selected_high + 1) * bin_size

    return VolumeProfile(
        poc=lows + (poc_index + 0.5) * bin_size,
        vah=min(vah, highs),
        val=max(val, lows),
        total_volume=total,
        bin_size=bin_size,
        low=lows,
        high=highs,
    )
