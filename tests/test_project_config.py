from pathlib import Path

import pytest

from tw_futures.project_config import ProjectConfigError, load_project_config, validate


def test_load_project_config():
    project = load_project_config()
    assert project.risk["capital_twd"] == 2_000_000
    assert project.paper["market"] == "TMF"
    assert project.execution["crash_recovery_policy"] == "auto_resume"
    assert "markets" in project.portfolio


def test_capital_mismatch_detected():
    project = load_project_config()
    project.risk["capital_twd"] = 1
    issues = validate(project)
    assert any("capital_twd" in i for i in issues)


def test_bad_manifest_rejected(tmp_path):
    p = tmp_path / "project.yaml"
    p.write_text("schema_version: 1\nincludes: [bad]\n", encoding="utf-8")
    with pytest.raises(ProjectConfigError):
        load_project_config(p)
