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
    """檢查 pid 是否還活著。

    ⚠️ Windows 上**不能**用 `os.kill(pid, 0)`：
    Python 把 signal 0 當成 `CTRL_C_EVENT`（signal.CTRL_C_EVENT == 0），
    會對整個 console 群組送出 Ctrl+C——實測會讓呼叫端行程被中斷或卡住。
    這在「舊鎖還在 → 判斷是否為死鎖」的路徑上會變成：重啟的程式把自己殺掉。

    POSIX 的 `os.kill(pid, 0)` 是單純的存在性檢查，維持原行為，
    但把 `PermissionError`（存在但沒權限）視為**存活**（fail-closed），
    避免「沒權限 → 誤判死鎖 → 兩個 runner 同時下單」。
    """
    if pid <= 0:
        return False
    if os.name == "nt":
        return _pid_alive_windows(pid)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _pid_alive_windows(pid: int) -> bool:
    """用 Win32 API 查詢（不送訊號）。"""
    import ctypes
    from ctypes import wintypes

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    STILL_ACTIVE = 259
    ERROR_ACCESS_DENIED = 5

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        # 存取被拒代表「存在但沒權限」→ 視為存活
        return ctypes.get_last_error() == ERROR_ACCESS_DENIED
    try:
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return True
        return code.value == STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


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
