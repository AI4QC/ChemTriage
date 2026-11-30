from __future__ import annotations

import json

import pytest

from scripts.compile_prompt_matched_ablation import CONDITIONS
from scripts.evaluate_prompt_matched_ablation import evaluate_ablation


def _write_unit(tmp_path, condition: str, repeat: str, mother: str, samples: list[str]) -> dict:
    run_dir = tmp_path / condition / repeat / mother
    raw_dir = run_dir / "raw"
    raw_dir.mkdir(parents=True)
    predictions = []
    for sample_id in samples:
        decision = ("approve", "escalate", "reject")[int(sample_id[-1])]
        prediction = {
            "sample_id": sample_id,
            "terminal_decision": decision,
            "run_metrics": {"api_calls": 1},
        }
        if condition == "Sol-Compact":
            prediction["run_metadata"] = {
                "temperature": 0.0,
                "top_p": 1.0,
                "max_output_tokens": 12288,
            }
            raw_condition = {"profile": "S-Sol"}
            decoding = None
        else:
            raw_condition = {"name": {
                "Terra-Ledger-Only": "LedgerOnly-S-Terra-v2",
                "Sol-Ledger-Only": "LedgerOnly-S-Sol-v2",
                "Ledger-Router": "MEOR-S-Terra-S-Sol-v3",
            }[condition]}
            decoding = {
                "temperature": 0.0,
                "top_p": 1.0,
                "max_output_tokens": 12288,
                "request_timeout_seconds": 600.0,
                "per_call_max_retries": 0,
                "prompt_mode": "obligation_router_v2",
            }
        raw = {
            "sample_id": sample_id,
            "code_version": "test-head",
            "condition": raw_condition,
            "prediction": prediction,
            "run_metrics": {
                "api_calls": 1,
                "elapsed_seconds": 2.0,
                "priced_cost_usd": 0.1,
                "max_retries_per_call": 0,
            },
        }
        if decoding is not None:
            raw["decoding"] = decoding
            if condition in {"Terra-Ledger-Only", "Sol-Ledger-Only"}:
                # The ledger-only runners record the prompt mode at the top level.
                raw["prompt_mode"] = "obligation_router_v2"
        (raw_dir / f"{sample_id}.json").write_text(json.dumps(raw))
        predictions.append(prediction)
    prediction_path = run_dir / "predictions.jsonl"
    prediction_path.write_text("".join(json.dumps(row) + "\n" for row in predictions))
    return {
        "condition": condition,
        "repeat": repeat,
        "mother_id": mother,
        "sample_ids": samples,
        "run_dir": str(run_dir),
        "predictions": str(prediction_path),
        "raw_dir": str(raw_dir),
        "command": [],
    }


def _fixture(tmp_path, *, repeats: int = 3, claim_eligible: bool = True):
    truth = []
    by_mother = {}
    for mother_index in range(2):
        mother = f"M{mother_index}"
        samples = [f"S{mother_index}-{variant}" for variant in range(3)]
        by_mother[mother] = samples
        for variant, sample_id in enumerate(samples):
            truth.append({
                "sample_id": sample_id,
                "mother_id": mother,
                "expected": {
                    "terminal_decision": ("approve", "escalate", "reject")[variant]
                },
            })
    units = [
        _write_unit(tmp_path, condition, f"r{repeat}", mother, samples)
        for condition in CONDITIONS
        for repeat in range(1, repeats + 1)
        for mother, samples in by_mother.items()
    ]
    plan = {
        "schema_version": "chemtriage_prompt_matched_ablation_plan_v1",
        "code_head": "test-head-full",
        "dataset_lock_sha256": "dataset",
        "protocol_sha256": "protocol",
        "dataset_split": "heldout" if claim_eligible else "development",
        "analysis_role": (
            "posthoc_explanatory_ablation" if claim_eligible else "engineering_pilot"
        ),
        "claim_eligible": claim_eligible,
        "repeats": repeats,
        "units": units,
    }
    return plan, truth


def test_evaluation_keeps_repeats_nested_under_mothers(tmp_path) -> None:
    plan, truth = _fixture(tmp_path)

    report = evaluate_ablation(plan, truth, draws=100, seed=7)

    assert report["independent_mothers"] == 2
    assert report["conditions"]["Ledger-Router"]["pooled_technical_repeats"]["n"] == 18
    assert report["conditions"]["Ledger-Router"]["repeat_agreement"]["unanimous_pct"] == 100.0
    contrast = report["paired_contrasts"]["router_vs_sol_ledger"][
        "mother_level_bootstrap"
    ]
    assert contrast["mothers"] == 2
    assert contrast["shared_runs"] == 18


def test_development_pilot_cannot_support_manuscript_claim(tmp_path) -> None:
    plan, truth = _fixture(tmp_path, repeats=1, claim_eligible=False)

    report = evaluate_ablation(plan, truth, draws=100, seed=7)

    assert report["analysis_role"] == "engineering_pilot"
    assert report["analysis_parameters"]["technical_repeats"] == 1
    assert report["conditions"]["Ledger-Router"]["repeat_agreement"][
        "unanimous_pct"
    ] is None
    assert report["router_claim_checks"]["eligible"] is False
    assert report["router_claim_checks"]["supports_capability_efficiency_claim"] is False


def test_evaluation_rejects_decoding_drift(tmp_path) -> None:
    plan, truth = _fixture(tmp_path)
    first = plan["units"][0]
    raw_path = next((tmp_path / first["condition"] / first["repeat"] / first["mother_id"] / "raw").glob("*.json"))
    raw = json.loads(raw_path.read_text())
    prediction_path = tmp_path / first["condition"] / first["repeat"] / first["mother_id"] / "predictions.jsonl"
    predictions = [json.loads(line) for line in prediction_path.read_text().splitlines()]
    predictions[0]["run_metadata"]["temperature"] = 0.7
    prediction_path.write_text("".join(json.dumps(row) + "\n" for row in predictions))

    with pytest.raises(ValueError, match="decoding differs"):
        evaluate_ablation(plan, truth, draws=20, seed=7)
