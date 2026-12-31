"""manual_mode 測試：模式 B 自訂進場/平倉 Z 的解析與存取。"""
from tw_futures.monitor.manual_mode import (
    ManualMode,
    load_manual_mode,
    parse_manual_command,
    save_manual_mode,
)


def test_parse_chinese_command():
    m = parse_manual_command("進場 Z=2.5 平倉 Z=1.0")
    assert m.enabled and m.entry_z == 2.5 and m.exit_z == 1.0
    assert m.exit_reversion == 1.5


def test_parse_english_command():
    m = parse_manual_command("entry 2.8 exit 1.2")
    assert m.entry_z == 2.8 and m.exit_z == 1.2


def test_exit_defaults_to_reversion_1_5():
    m = parse_manual_command("進場 Z=3.0")
    assert m.entry_z == 3.0 and m.exit_z == 1.5


def test_unknown_returns_none():
    assert parse_manual_command("狀態") is None
    assert parse_manual_command("hello") is None


def test_roundtrip(tmp_path):
    p = tmp_path / "manual_mode.json"
    save_manual_mode(p, ManualMode(enabled=True, entry_z=2.5, exit_z=1.0))
    m = load_manual_mode(p)
    assert m.enabled and m.entry_z == 2.5 and m.exit_z == 1.0


def test_load_missing_returns_default(tmp_path):
    m = load_manual_mode(tmp_path / "nope.json")
    assert not m.enabled and m.entry_z == 2.0 and m.exit_z == 1.0
