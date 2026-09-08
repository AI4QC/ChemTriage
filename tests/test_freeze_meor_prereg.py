from __future__ import annotations

from scripts.freeze_meor_prereg import manifest


def test_prereg_freezes_mechanism_design_and_heldout_boundaries(tmp_path) -> None:
    power = tmp_path / "power.json"
    power.write_text("{}\n", encoding="utf-8")

    payload = manifest("2026-08-30", power)

    assert payload["status"] == "mechanism_and_design_frozen_heldout_audit_pending"
    assert payload["execution"]["primary_independent_unit"] == "mother_id"
    assert payload["execution"]["repeats"] == 3
    assert len(payload["execution"]["balanced_run_order"]) == 3
    assert payload["mechanism"]["condition_fingerprint"]
    assert payload["mechanism"]["runtime_fingerprint"]
    assert payload["data_roles"]["heldout"]["minimum_mothers"] == 34
    assert "prompt tuning" in payload["data_roles"]["heldout"]["forbidden"]
    assert payload["provider_protocol"]["openrouter_requests_allowed"] is False
    assert payload["validation_policy"]["accepted_postbuild_reviewer_types"] == [
        "human", "source_bound_author_ai_audit",
    ]
    assert "must not be described as human-validated" in payload[
        "validation_policy"
    ]["claim_boundary"]
    assert payload["decision_thresholds"]["vs_s_sol"]["bta"]["margin_pp"] == 5.0
    assert "a projection is reported as a measured run" in payload["invalidators"]
