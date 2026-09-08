from __future__ import annotations

from scripts.freeze_meor_prereg import manifest
from scripts.verify_meor_prereg import verify


def _manifest(tmp_path):
    power = tmp_path / "power.json"
    power.write_text("{}\n", encoding="utf-8")
    return manifest("2026-08-30", power), power


def test_current_runtime_matches_frozen_manifest_shape(tmp_path) -> None:
    payload, _ = _manifest(tmp_path)

    assert verify(payload) == []


def test_runtime_drift_invalidates_preregistration(tmp_path) -> None:
    payload, _ = _manifest(tmp_path)
    payload["mechanism"]["runtime_fingerprint"] = "stale"

    problems = verify(payload)

    assert any("runtime fingerprint differs" in problem for problem in problems)


def test_power_artifact_drift_invalidates_preregistration(tmp_path) -> None:
    payload, power = _manifest(tmp_path)
    power.write_text('{"changed": true}\n', encoding="utf-8")

    problems = verify(payload)

    assert any("power artifact differs" in problem for problem in problems)
