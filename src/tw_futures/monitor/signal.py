"""價差策略純邏輯：spread/Z 計算 + 倉位狀態機（與券商/報價源無關）。

從 monitor_spread.py 抽出的「策略」層，方便單獨測試、也方便未來換策略。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np

# 匯率加權係數（與 monitor_spread.py 一致）：s = ln(TXF) − ln(TWN) − w·ln(FX)
W_COEF = 0.25


def compute_spread(
    txf_mid: float,
    twn_price: float,
    fx_usdtwd: float,
    mean: float,
    std: float,
) -> tuple[float, float]:
    """算 log 價差與 Z-score。回傳 (spread, z)。"""
    spread = np.log(txf_mid) - np.log(twn_price) - W_COEF * np.log(fx_usdtwd)
    z = (spread - mean) / std
    return float(spread), float(z)


@dataclass
class Decision:
    """一步倉位決策。"""

    state: str                  # "flat" | "long" | "short"
    signal: Optional[str]       # 進出場訊號文字（None = 不動作）
    reason: Optional[str]       # "entry" | "revert" | "stop" | None


def decide_signal(
    state: str,
    z: float,
    spread: float,
    *,
    entry_z: Optional[float] = None,
    entry_spread: Optional[float] = None,
    entry_z_thresh: float = 2.0,
    exit_reversion: float = 1.5,
    stop_pct: float = 0.03,
) -> Decision:
    """倉位狀態機：依當前狀態 + Z + spread 決定下一狀態。

    進場 |Z|>entry_z_thresh；出場：即時 Z 收斂到進場 Z±exit_reversion；-stop_pct 硬停損。
    """
    if state == "flat":
        if z < -entry_z_thresh:
            return Decision("long", f"🟢 買入訊號（做多價差）：Z={z:+.2f}", "entry")
        if z > entry_z_thresh:
            return Decision("short", f"🔴 買入訊號（做空價差）：Z={z:+.2f}", "entry")
        return Decision("flat", None, None)

    if state == "long":
        if entry_z is not None and z >= entry_z + exit_reversion:
            return Decision("flat", f"⚪ 平倉訊號（做多價差了結）：Z={z:+.2f}", "revert")
        if entry_spread is not None and (spread - entry_spread) < -stop_pct:
            return Decision("flat", "⛔ 停損訊號（做多價差，-3% 安全網）", "stop")
        return Decision("long", None, None)

    if state == "short":
        if entry_z is not None and z <= entry_z - exit_reversion:
            return Decision("flat", f"⚪ 平倉訊號（做空價差了結）：Z={z:+.2f}", "revert")
        if entry_spread is not None and (entry_spread - spread) < -stop_pct:
            return Decision("flat", "⛔ 停損訊號（做空價差，-3% 安全網）", "stop")
        return Decision("short", None, None)

    raise ValueError(f"未知倉位狀態：{state}")
