from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from tw_futures.config import Config
from tw_futures.quality_gate import QualityGateError, enforce_csv_quality


def _write_csv(path: Path, rows: int):
    index = pd.date_range("2026-01-05 08:46", periods=rows, freq="1min", tz="Asia/Taipei")
    frame = pd.DataFrame(
        {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 100.0},
        index=index,
    )
    frame.to_csv(path, index_label="ts")


def test_quality_gate_rejects_low_quality(tmp_path):
    _write_csv(tmp_path / "2330.csv", 20)
    config = Config.load("config/config.yaml")
    config.symbols = [config.symbols[0]]
    config.data.csv_dir = tmp_path
    with pytest.raises(QualityGateError, match="資料品質未達門檻"):
        enforce_csv_quality(config, date(2026, 1, 5), date(2026, 1, 5), min_score=70)


def test_quality_gate_accepts_clean_data(tmp_path):
    _write_csv(tmp_path / "2330.csv", 300)
    config = Config.load("config/config.yaml")
    config.symbols = [config.symbols[0]]
    config.data.csv_dir = tmp_path
    reports = enforce_csv_quality(config, date(2026, 1, 5), date(2026, 1, 5), min_score=70)
    assert reports[0].score >= 70


def test_quality_gate_can_be_disabled_by_config():
    config = Config.load("config/config.yaml")
    assert config.data.quality_gate is True
    assert config.data.quality_min_score == 70.0
