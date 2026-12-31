"""模式 B（人為單次）參數：進場 Z / 平倉 Z，供 evaluate 用。

模式 A（自動化）＝ entry_z=2.0、exit_reversion=1.5。
模式 B（單次）＝使用者指定進場 Z 與平倉 Z；exit_reversion = 進場Z − 平倉Z。
兩者共用 decide_signal，只差參數，零邏輯改動。
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional


@dataclass
class ManualMode:
    enabled: bool = False
    entry_z: float = 2.0
    exit_z: float = 1.0

    @property
    def exit_reversion(self) -> float:
        """進場 Z 與平倉 Z 的差距（供 decide_signal 的 exit_reversion）。"""
        return self.entry_z - self.exit_z


def parse_manual_command(text: str) -> Optional[ManualMode]:
    """解析 Telegram 指令「進場 Z=2.5 平倉 Z=1.0」→ ManualMode。不認識 → None。

    接受中英關鍵字：進場/entry、平倉/exit。平倉 Z 可省略（預設收斂 1.5）。
    """
    t = text.lower()
    if "進場" not in t and "entry" not in t:
        return None
    entry_m = re.search(r"(?:進場|entry)\D*([\d.]+)", t)
    if not entry_m:
        return None
    exit_m = re.search(r"(?:平倉|exit)\D*([\d.]+)", t)
    entry_z = float(entry_m.group(1))
    exit_z = float(exit_m.group(1)) if exit_m else entry_z - 1.5
    return ManualMode(enabled=True, entry_z=entry_z, exit_z=exit_z)


def load_manual_mode(path: Path) -> ManualMode:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return ManualMode(enabled=bool(data.get("enabled")),
                          entry_z=float(data.get("entry_z", 2.0)),
                          exit_z=float(data.get("exit_z", 1.0)))
    except Exception:
        return ManualMode()


def save_manual_mode(path: Path, mode: ManualMode) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(mode), ensure_ascii=False), encoding="utf-8")
