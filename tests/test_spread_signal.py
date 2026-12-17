"""價差策略純邏輯（signal.py）單元測試。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tw_futures.monitor.signal import compute_spread, decide_signal


def test_compute_spread():
    # 用接近的數字，驗證 spread 與 z 的方向性
    spread, z = compute_spread(txf_mid=22000.0, twn_price=1900.0, fx_usdtwd=32.0, mean=2.45, std=0.02)
    assert isinstance(spread, float) and isinstance(z, float)
    # 更高 TXF → 更大 spread → z 更大
    _, z2 = compute_spread(txf_mid=23000.0, twn_price=1900.0, fx_usdtwd=32.0, mean=2.45, std=0.02)
    assert z2 > z


def test_entry_long_short():
    d = decide_signal("flat", z=-2.5, spread=0.0)
    assert (d.state, d.reason) == ("long", "entry")
    d = decide_signal("flat", z=+2.5, spread=0.0)
    assert (d.state, d.reason) == ("short", "entry")
    d = decide_signal("flat", z=-1.0, spread=0.0)
    assert (d.state, d.reason) == ("flat", None)


def test_exit_revert():
    # long 進場 z=-2.5 → z 回升到 entry_z+1.5=-1.0 → revert
    d = decide_signal("long", z=-0.9, spread=0.0, entry_z=-2.5)
    assert (d.state, d.reason) == ("flat", "revert")
    # short 進場 z=+2.5 → z 回落到 entry_z-1.5=+1.0 → revert
    d = decide_signal("short", z=0.9, spread=0.0, entry_z=2.5)
    assert (d.state, d.reason) == ("flat", "revert")


def test_stop():
    # long：spread 從 entry 跌 3% 以上 → stop
    d = decide_signal("long", z=-2.5, spread=0.94, entry_z=-2.5, entry_spread=1.00)
    assert (d.state, d.reason) == ("flat", "stop")
    # short：spread 從 entry 漲 3% 以上 → stop
    d = decide_signal("short", z=2.5, spread=1.06, entry_z=2.5, entry_spread=1.00)
    assert (d.state, d.reason) == ("flat", "stop")


def test_hold():
    d = decide_signal("long", z=-3.0, spread=0.99, entry_z=-2.5, entry_spread=1.00)
    assert (d.state, d.reason) == ("long", None)
