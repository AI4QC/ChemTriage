from __future__ import annotations

import hashlib
import json

import scripts.verify_meor_dataset_lock as verifier


def test_new_ablation_can_verify_data_files_without_reusing_old_runtime_fingerprint(
    tmp_path, monkeypatch
) -> None:
    mechanism = tmp_path / "mechanism.json"
    mechanism.write_text(json.dumps({"schema_version": "test"}))
    payload = {
        "schema_version": "meor_dataset_lock_v1",
        "files": {
            "mechanism_manifest": {
                "path": str(mechanism),
                "sha256": hashlib.sha256(mechanism.read_bytes()).hexdigest(),
            }
        },
        "dataset": {
            "development_pool_mother_ids": [],
            "mother_ids": [],
            "heldout_mother_ids": [],
            "dropped_development_mother_ids": [],
            "mother_count": 0,
            "heldout_mother_count": 0,
        },
    }
    monkeypatch.setattr(
        verifier,
        "verify_mechanism",
        lambda _: ["runtime fingerprint differs"],
    )

    assert verifier.verify(payload) == [
        "mechanism: runtime fingerprint differs"
    ]
    assert verifier.verify(payload, verify_current_mechanism=False) == []
