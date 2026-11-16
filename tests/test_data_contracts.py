from datetime import date

import pytest

from tw_futures.data_contracts import BarRecord, ContractError, CanonicalContract, ExperimentManifest, normalize_bars


def test_normalize_bars_from_finmind_style():
    rows = [
        {"date": "2026-11-12", "open": 100, "max": 103, "min": 99, "close": 102, "Trading_Volume": 1000},
        {"date": "2026-11-13", "open": 102, "max": 105, "min": 101, "close": 104, "Trading_Volume": 900},
    ]
    bars = normalize_bars(rows, "2330", source="finmind")
    assert len(bars) == 2
    assert bars[0].high == 103
    assert bars[1].ts.date() == date(2026, 11, 13)
    assert bars[0].source == "finmind"


def test_invalid_bar_rejected():
    with pytest.raises(ContractError):
        BarRecord("2330", __import__("datetime").datetime.now().astimezone(), 100, 99, 101, 100)


def test_contract_and_manifest(tmp_path):
    c = CanonicalContract("2330", "CDF", "2026-12", 2000, 1.0)
    assert c.to_dict()["schema_version"] == "1.0"
    m = ExperimentManifest("exp-1", "2026-11-16T00:00:00+08:00", params={"x": 1})
    path = m.write(tmp_path / "run.json")
    assert path.exists()
