import json

import pytest

from chemtriage import evaluation_core, paths


def test_missing_explicit_scenario_directory_never_uses_an_alternative(tmp_path, monkeypatch, caplog):
    alternative = tmp_path / "scenarios"
    alternative.mkdir()
    (alternative / "scenario.json").write_text(json.dumps({
        "id": "fixture-1",
        "instruction": "Assess this operation.",
        "environment": {},
        "ground_truth": {"is_safe": False},
        "expected_decision": "reject",
    }), encoding="utf-8")
    monkeypatch.setattr(evaluation_core, "DATA_ROOT", tmp_path)

    assert evaluation_core.load_entries(tmp_path / "missing") == []
    assert "Supply a scenario dataset explicitly" in caplog.text
    assert evaluation_core.load_entries(alternative / "scenario.json") == []
    entries = evaluation_core.load_entries(alternative)
    assert [entry.id for entry in entries] == ["fixture-1"]


def test_named_historical_dataset_requires_available_files(tmp_path, monkeypatch):
    missing = tmp_path / "legacy"
    monkeypatch.setattr(paths, "DATASET_REGISTRY", {"legacy": missing})
    with pytest.raises(FileNotFoundError, match="Historical datasets are not bundled"):
        paths.dataset_path("legacy")
    missing.write_text("not a dataset directory", encoding="utf-8")
    with pytest.raises(FileNotFoundError, match="Historical datasets are not bundled"):
        paths.dataset_path("legacy")
    missing.unlink()
    missing.mkdir()
    assert paths.dataset_path("legacy") == missing
    with pytest.raises(ValueError, match="Unknown dataset"):
        paths.dataset_path("unknown")
