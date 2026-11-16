import json
from pathlib import Path

from tw_futures.ops.read_model import build_read_model


def test_build_read_model(tmp_path):
    (tmp_path / "reports/data_health").mkdir(parents=True)
    (tmp_path / "reports/paper").mkdir(parents=True)
    (tmp_path / "reports/risk").mkdir(parents=True)
    (tmp_path / "reports/ops").mkdir(parents=True)
    (tmp_path / "reports/data_health/latest.json").write_text(json.dumps({"overall": "OK", "checks": []}), encoding="utf-8")
    (tmp_path / "reports/paper/paper_state.json").write_text(json.dumps({"asof": "2026-11-13", "market": "TMF", "side": "SELL", "contracts": 1}), encoding="utf-8")
    (tmp_path / "reports/risk/status.json").write_text(json.dumps({"overall": "OK", "checks": []}), encoding="utf-8")
    (tmp_path / "reports/ops/status.json").write_text(json.dumps({"overall": "WARN", "warnings": ["x"]}), encoding="utf-8")
    model = build_read_model(tmp_path)
    assert model["overall"] == "WARN"
    assert model["paper"]["market"] == "TMF"
    assert model["agents"]
    assert (tmp_path / "reports/ops/read_model.json").exists()
