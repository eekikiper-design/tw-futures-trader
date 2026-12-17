"""pytest 路徑設定：把 src/ 加到 sys.path，讓測試能 import tw_futures。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
