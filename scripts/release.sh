#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
PY="${PY:-../.venv/bin/python}"
VERSION="$("$PY" -c 'from tw_futures import __version__; print(__version__)')"
echo "release version: $VERSION"

# 1) 讓 README 頂端版本與 manifest 對齊目前版本
"$PY" - "$VERSION" <<'PYEOF'
import re, sys
from pathlib import Path
v = sys.argv[1]
p = Path("README.md")
s = p.read_text(encoding="utf-8")
s = re.sub(r"> 目前版本 \*\*v[0-9.]+（private repo）\*\*", f"> 目前版本 **v{v}**（private repo）", s)
p.write_text(s, encoding="utf-8")
PYEOF
"$PY" scripts/build_data_manifest.py >/dev/null

# 2) 驗證 gate
"$PY" scripts/validation_suite.py --stress-trials 200

# 3) 提交 + tag + push + release
git add README.md data/manifest.json
git commit -m "release v${VERSION}" || echo "nothing to commit"
git tag -a "v${VERSION}" -m "v${VERSION}" 2>/dev/null || true
git push origin main
git push origin "v${VERSION}"
gh release create "v${VERSION}" --generate-notes || echo "release create skipped/failed"
echo "done: v${VERSION}"
