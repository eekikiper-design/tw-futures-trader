"""執行前 gate：雙邊保證金＋可執行口數＋KILL_SWITCH，未達標不予執行。

順序：KILL_SWITCH（開倉擋、平倉放行）→ 保證金 → 口數。
純判定邏輯；保證金/口數的實際計算由 margin_check / margin_sizing 提供，注入布林結果。
"""
from __future__ import annotations

from typing import Tuple


def execution_gate(kill_active: bool, margin_sufficient: bool,
                   qty_available: bool, reduce_only: bool) -> Tuple[bool, str]:
    """執行前 gate。回傳 (通過?, 阻擋原因)。

    - kill_active：KILL_SWITCH 是否啟動。
    - margin_sufficient：雙邊保證金是否足夠（約當台幣）。
    - qty_available：可執行口數是否 > 0。
    - reduce_only：是否為平倉（True=平倉，KILL_SWITCH 放行）。
    """
    if kill_active and not reduce_only:
        return False, "KILL_SWITCH 已啟動，禁開新倉"
    if not margin_sufficient:
        return False, "雙邊保證金不足"
    if not qty_available:
        return False, "可執行口數不足"
    return True, ""
