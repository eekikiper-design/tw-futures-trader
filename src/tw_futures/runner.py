"""Runner 鎖與啟動重試（P1）。

目的：
- 同一時間只能有一個 paper/live 程序，避免重複下單。
- 舊鎖若 PID 已死，自動清除。
- 啟動失敗可重試（連線/登入暫時失敗）。
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

from .constants import TAIPEI
from .logger import get_logger

log = get_logger(__name__)


class RunnerLockError(RuntimeError):
    pass


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False
    except OSError:
        return False


class RunnerLock:
    def __init__(self, path: str | Path = "data/runner.lock", mode: str = ""):
        self.path = Path(path)
        self.mode = mode
        self._owned = False

    def acquire(self) -> "RunnerLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            try:
                payload = json.loads(self.path.read_text(encoding="utf-8"))
                pid = int(payload.get("pid"))
            except (OSError, ValueError, TypeError, json.JSONDecodeError):
                pid = -1
            if pid > 0 and _pid_alive(pid):
                raise RunnerLockError(
                    f"已有 runner 在執行（pid={pid}，lock={self.path}）"
                )
            # 舊鎖／死鎖：清除
            try:
                self.path.unlink()
            except FileNotFoundError:
                pass

        try:
            fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError as exc:
            raise RunnerLockError(f"runner lock 已被占用：{self.path}") from exc
        try:
            payload = {
                "pid": os.getpid(),
                "mode": self.mode,
                "started_at": datetime.now(tz=TAIPEI).isoformat(),
            }
            os.write(fd, json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        finally:
            os.close(fd)
        self._owned = True
        log.info("runner lock acquired: %s", self.path)
        return self

    def release(self) -> None:
        if self._owned:
            try:
                self.path.unlink()
            except FileNotFoundError:
                pass
            self._owned = False
            log.info("runner lock released: %s", self.path)

    def __enter__(self) -> "RunnerLock":
        return self.acquire()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.release()


def read_lock(path: str | Path = "data/runner.lock") -> Optional[dict]:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def retry_call(
    fn: Callable[[], Any],
    attempts: int = 3,
    delay_seconds: float = 2.0,
    label: str = "operation",
) -> Any:
    attempts = max(1, int(attempts))
    last_error: Optional[Exception] = None
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - 啟動失敗要重試
            last_error = exc
            if attempt >= attempts:
                break
            wait = min(10.0, delay_seconds * (2 ** (attempt - 1)))
            log.warning("%s 失敗（%d/%d）：%s；%.1fs 後重試", label, attempt, attempts, exc, wait)
            time.sleep(wait)
    assert last_error is not None
    raise last_error
