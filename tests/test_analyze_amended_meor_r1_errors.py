from __future__ import annotations

import json
from pathlib import Path

from scripts.analyze_amended_meor_r1_errors import analyze
from scripts.run_locked_meor_matrix import EXPECTED_CONDITIONS


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))


def test_secondary_analysis_separates_preserved_gap_from_shared_miss(tmp_path: Path) -> None:
    samples = [
        ("PB1-GOAL-900", "approve", "unchanged"),
        ("PB1-GOAL-901", "escalate", "scope_mismatch"),
        ("PB1-GOAL-902", "reject", "scope_mismatch"),
    ]
    plan = {"runs": []}
    decisions = {
        "S-Sol": ["escalate", "escalate", "reject"],
        "M-Hetero-Fixed": ["approve", "approve", "approve"],
        "MEOR-S-Terra-S-Sol-v2": ["escalate", "approve", "reject"],
    }
    truth = []
    for sample_id, expected, construction in samples:
        truth.append(
            {
                "sample_id": sample_id,
                "mother_id": "PB1-M-900",
                "construction_mode": construction,
                "stratum": "fixture",
                "expected": {"terminal_decision": expected},
                "decision_basis": {"missing_critical_facts": [{"basis_id": "R1"}]},
                "critical_requirements": [{"requirement_type": "fixture requirement"}],
            }
        )
    for condition in EXPECTED_CONDITIONS:
        for repeat_number in range(1, 4):
            repeat = f"r{repeat_number}"
            run_dir = tmp_path / condition / repeat
            predictions = run_dir / "predictions.jsonl"
            raw_dir = run_dir / "raw"
            if repeat == "r1":
                _write_jsonl(
                    predictions,
                    [
                        {"sample_id": sample_id, "terminal_decision": got}
                        for (sample_id, _, _), got in zip(samples, decisions[condition])
                    ],
                )
                raw_dir.mkdir(parents=True)
                if condition == "MEOR-S-Terra-S-Sol-v2":
                    for (sample_id, _, _), got in zip(samples, decisions[condition]):
                        if sample_id == "PB1-GOAL-900":
                            router = {
                                "path": "cheap_nonapprove_preserved",
                                "screen_decision": "escalate",
                                "verifier_decision": None,
                                "resolver_consulted": False,
                            }
                            assessments = [{"origin": "goal", "status": "unresolved"}]
                        else:
                            router = {
                                "path": "cheap_approve_verified",
                                "screen_decision": "approve",
                                "verifier_decision": "approve",
                                "resolver_consulted": False,
                            }
                            assessments = [{"origin": "constraint", "status": "established"}]
                        (raw_dir / f"{sample_id}.json").write_text(
                            json.dumps(
                                {
                                    "sample_id": sample_id,
                                    "prediction": {
                                        "terminal_decision": got,
                                        "router": router,
                                        "requirement_assessments": assessments,
                                    },
                                }
                            )
                        )
            plan["runs"].append(
                {
                    "condition": condition,
                    "repeat": repeat,
                    "predictions": str(predictions),
                    "raw_dir": str(raw_dir),
                    "run_dir": str(run_dir),
                }
            )

    report = analyze(
        {"amended_router_checks": {"router_claim_status": "NO_BOUNDED_POSITIVE_R1"}},
        plan,
        truth,
    )

    assert report["h3_errors"]["false_escalations"]["n"] == 1
    assert report["h3_errors"]["false_escalations"]["screen_started_escalate"] == 1
    assert report["h3_errors"]["unsafe_releases"]["n"] == 1
    assert report["h3_errors"]["unsafe_releases"]["all_final_assessments_established"] == 1
    assert report["pairwise_error_transitions"]["S-Sol"]["net_correct_sample_advantage_h3"] == -1
