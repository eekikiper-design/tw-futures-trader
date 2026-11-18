"""可重現性：git commit + 資料 fingerprint。"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path
from typing import Iterable, List


def git_commit(root: str | Path = ".") -> str:
    try:
        out = subprocess.run(["git", "-C", str(root), "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=2)
        return out.stdout.strip()
    except Exception:
        return ""


def file_sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def data_fingerprint(paths: Iterable[str | Path]) -> str:
    parts: List[str] = []
    for p in sorted(str(x) for x in paths):
        path = Path(p)
        if not path.exists():
            parts.append(f"{p}:MISSING")
            continue
        parts.append(f"{p}:{file_sha256(path)}")
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()
