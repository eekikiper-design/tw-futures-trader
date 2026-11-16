"""檔案式 kill switch（人工建立/移除）。"""

from __future__ import annotations

from pathlib import Path
from typing import Optional


class KillSwitch:
    def __init__(self, path: str | Path = "KILL_SWITCH") -> None:
        self.path = Path(path)

    @property
    def active(self) -> bool:
        return self.path.exists()

    def reason(self) -> Optional[str]:
        if not self.active:
            return None
        try:
            return self.path.read_text(encoding="utf-8").strip() or "kill switch active"
        except OSError:
            return "kill switch active"

    def activate(self, reason: str = "manual") -> None:
        self.path.write_text(reason, encoding="utf-8")

    def deactivate(self) -> None:
        self.path.unlink(missing_ok=True)
