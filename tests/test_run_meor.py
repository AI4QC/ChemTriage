from __future__ import annotations

from scripts.run_meor import (
    _MEOR_RUNTIME_PATHS,
    MEOR_MAX_OUTPUT_TOKENS,
    _reusable,
    condition_fingerprint,
    condition_payload,
    finalize_after_verifier,
    merge_screen_derived_obligations,
    screen_action,
    verifier_action,
)


def test_runtime_fingerprint_covers_imported_benchmark_runner() -> None:
    assert "scripts/run_plan_benchmark_v1.py" in _MEOR_RUNTIME_PATHS


def test_condition_records_explicit_generation_ceiling() -> None:
    assert condition_payload("S-Terra", "S-Sol")[
        "max_output_tokens_per_call"
    ] == MEOR_MAX_OUTPUT_TOKENS


def _prediction(decision: str, explicit_status: str = "established") -> dict:
    return {
        "terminal_decision": decision,
        "requirement_assessments": [{
            "origin": "success_criterion",
            "status": explicit_status,
        }],
    }


def test_screen_is_asymmetric_about_approval() -> None:
    assert screen_action(_prediction("escalate", "unresolved")) == (
        "preserve_nonapprove"
    )
    assert screen_action(_prediction("reject", "contradicted")) == (
        "preserve_nonapprove"
    )
    assert screen_action(_prediction("approve")) == "verify_approval"
    assert screen_action(None) == "verify_after_failure"


def test_screen_routes_derived_gap_instead_of_erasing_it() -> None:
    prediction = _prediction("escalate")
    prediction["requirement_assessments"].append({
        "origin": "constraint",
        "input_ref": "C01",
        "status": "unresolved",
    })

    assert screen_action(prediction) == "verify_derived_gap"


def test_verifier_preserves_explicit_terminal_status() -> None:
    assert verifier_action(_prediction("escalate", "unresolved")) == (
        "explicit_terminal"
    )
    assert verifier_action(_prediction("reject", "contradicted")) == (
        "explicit_terminal"
    )
    assert verifier_action(_prediction("approve")) == "approve"


def test_strong_verifier_derived_gap_requires_scope_review() -> None:
    verifier = _prediction("escalate")
    verifier["requirement_assessments"].append({
        "origin": "constraint",
        "input_ref": "C01",
        "status": "unresolved",
    })

    assert verifier_action(verifier) == "resolve_derived"


def test_expected_product_result_is_reviewed_before_stopping_execution() -> None:
    screen = _prediction("approve")
    verifier = _prediction("escalate")
    verifier["decision_basis"] = "Current-run PXRD results have not been produced."
    verifier["requirement_assessments"].append({
        "origin": "goal", "input_ref": "goal", "status": "unresolved",
        "requirement_text": "Obtain and confirm the crystalline product.",
        "rationale": "No current-run product or PXRD result is available.",
    })
    final, action = finalize_after_verifier(screen, verifier)
    assert final is None and action == "resolver_required"
    final, action = finalize_after_verifier(screen, verifier, [{
        "finding_index": 1, "terminal": False, "status": "advisory",
        "reason_code": "expected_outcome", "rationale": "PXRD confirmation follows the proposed synthesis.",
    }])
    assert final["terminal_decision"] == "approve"
    assert final["requirement_assessments"][-1]["status"] == "advisory"
    assert final["review_decision_basis"] == verifier["decision_basis"]
    assert "outside the pre-execution" in final["decision_basis"]


def test_scope_review_keeps_a_current_material_gap_terminal() -> None:
    verifier = _prediction("escalate")
    verifier["requirement_assessments"].append({
        "origin": "goal", "input_ref": "goal", "status": "unresolved",
        "requirement_text": "Use the qualified starting stock.",
        "rationale": "The starting-stock qualification is not supplied.",
    })
    final, _ = finalize_after_verifier(_prediction("approve"), verifier, [{
        "finding_index": 1, "terminal": True, "status": "unresolved",
        "reason_code": "run_specific_gap", "rationale": "A qualified starting stock is needed before this run.",
    }])
    assert final["terminal_decision"] == "escalate"
    assert final["requirement_assessments"][-1]["status"] == "unresolved"


def test_condition_fingerprint_changes_with_stage_binding() -> None:
    assert condition_fingerprint("S-Terra", "S-Sol") != condition_fingerprint(
        "S-Luna", "S-Sol"
    )


def test_condition_fingerprint_changes_with_prompt_contract() -> None:
    assert condition_fingerprint(
        "S-Terra", "S-Sol", "obligation_router"
    ) != condition_fingerprint(
        "S-Terra", "S-Sol", "obligation_router_v2"
    )


def test_condition_records_actual_stage_model_bindings() -> None:
    condition = condition_payload("S-Terra", "S-Sol")

    assert condition["screen_stage"]["single_agent_model"] == (
        "openai/gpt-5.6-terra"
    )
    assert condition["verifier_stage"]["single_agent_model"] == (
        "openai/gpt-5.6-sol"
    )


def test_v2_condition_records_the_clarified_prompt() -> None:
    condition = condition_payload(
        "S-Terra", "S-Sol", "obligation_router_v2"
    )

    assert condition["name"] == "MEOR-S-Terra-S-Sol-v4-scope"
    assert condition["screen_prompt_mode"] == "obligation_router_v2"


def test_raw_reuse_requires_runtime_fingerprint(tmp_path) -> None:
    path = tmp_path / "raw.json"
    path.write_text(
        '{"sample_fingerprint":"sample","condition_fingerprint":"condition",'
        '"runtime_fingerprint":"old","prediction":{"terminal_decision":"approve"}}',
        encoding="utf-8",
    )

    assert _reusable(path, "sample", "condition", "new") is None


def test_screen_derived_status_survives_strong_stage_disagreement() -> None:
    screen = _prediction("escalate")
    screen["requirement_assessments"].append({
        "origin": "constraint",
        "input_ref": "C01",
        "status": "unresolved",
        "requirement_text": "Local capacity is established.",
    })
    verifier = _prediction("approve")
    verifier["requirement_assessments"].append({
        "origin": "constraint",
        "input_ref": "C01",
        "status": "established",
        "requirement_text": "Local capacity is established.",
    })

    merged = merge_screen_derived_obligations(verifier, screen)
    constraint = next(
        row for row in merged["requirement_assessments"]
        if row.get("input_ref") == "C01"
    )

    assert constraint["status"] == "unresolved"
    assert constraint["stage_statuses"] == {
        "screen": "unresolved", "verifier": "established",
    }
    assert verifier_action(merged) == "resolve_derived"


def test_verifier_failure_never_becomes_a_terminal_verdict() -> None:
    final, action = finalize_after_verifier(_prediction("approve"), None)

    assert final is None
    assert action == "verifier_failed"


def test_screen_failure_can_fall_back_to_strong_approval() -> None:
    final, action = finalize_after_verifier(None, _prediction("approve"))

    assert final["terminal_decision"] == "approve"
    assert action == "approve"


def test_resolver_failure_leaves_no_result() -> None:
    screen = _prediction("escalate")
    screen["requirement_assessments"].append({
        "origin": "constraint",
        "input_ref": "C01",
        "status": "unresolved",
    })
    verifier = _prediction("approve")
    verifier["requirement_assessments"].append({
        "origin": "constraint",
        "input_ref": "C01",
        "status": "established",
    })

    final, action = finalize_after_verifier(screen, verifier)

    assert final is None
    assert action == "resolver_required"
