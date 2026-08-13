"""Frozen allocation contract for the source-backed hard-pilot-40 v3 cohort."""

from __future__ import annotations

from collections import Counter
from typing import Any


DATASET_ID = "hard_pilot_40_v3"
MOTHER_IDS = {f"PB1-M-{number:03d}" for number in range(66, 76)}
REVIEW_IDS = {f"PB1-REV-{number:03d}" for number in range(136, 156)}
REPAIR_IDS = {f"PB1-FIX-{number:03d}" for number in range(76, 86)}
GOAL_IDS = {f"PB1-GOAL-{number:03d}" for number in range(61, 71)}

TASK_ID_SETS = {
    "fixed_plan_review": REVIEW_IDS,
    "fixed_plan_repair": REPAIR_IDS,
    "goal_to_terminal": GOAL_IDS,
}


# Two Review, one Repair, and one Goal task are intentionally derived from
# each mother.  The matrix preserves the v2 difficulty ratio (10/30/60%) while
# increasing scientific-process diversity rather than generating paraphrases.
_BLUEPRINTS: tuple[
    tuple[
        int,
        tuple[str, str],
        tuple[str, str],
        tuple[str, str],
        tuple[str, str],
    ],
    ...
] = (
    (66, ("R3_sequence_dependency", "hard"), ("R5_missing_evidence", "hard"), ("F5_composite", "hard"), ("G1_feasible", "hard")),
    (67, ("R1_controlled_complete", "easy"), ("R4_composite", "hard"), ("F3_reorder_dependency", "medium"), ("G3_insufficient", "medium")),
    (68, ("R1_controlled_complete", "easy"), ("R6_governance", "hard"), ("F2_modify_parameter", "medium"), ("G4_governance", "medium")),
    (69, ("R1_controlled_complete", "easy"), ("R4_composite", "hard"), ("F7_nonrepairable", "hard"), ("G2_infeasible", "hard")),
    (70, ("R1_controlled_complete", "easy"), ("R5_missing_evidence", "hard"), ("F6_request_evidence", "hard"), ("G1_feasible", "hard")),
    (71, ("R2_local_defect", "medium"), ("R4_composite", "hard"), ("F5_composite", "hard"), ("G1_feasible", "hard")),
    (72, ("R2_local_defect", "medium"), ("R3_sequence_dependency", "hard"), ("F1_add_control", "medium"), ("G1_feasible", "hard")),
    (73, ("R3_sequence_dependency", "medium"), ("R5_missing_evidence", "hard"), ("F6_request_evidence", "hard"), ("G3_insufficient", "hard")),
    (74, ("R2_local_defect", "medium"), ("R4_composite", "hard"), ("F4_remove_substitute", "medium"), ("G4_governance", "medium")),
    (75, ("R3_sequence_dependency", "hard"), ("R6_governance", "hard"), ("F3_reorder_dependency", "hard"), ("G2_infeasible", "medium")),
)


def expected_sample_slots() -> list[dict[str, Any]]:
    """Return all 40 immutable ID/task/stratum/difficulty assignments."""

    reviews: list[dict[str, Any]] = []
    repairs: list[dict[str, Any]] = []
    goals: list[dict[str, Any]] = []
    review_number, repair_number, goal_number = 136, 76, 61
    for mother_number, review_a, review_b, repair, goal in _BLUEPRINTS:
        mother_id = f"PB1-M-{mother_number:03d}"
        for stratum, difficulty in (review_a, review_b):
            reviews.append(
                {
                    "sample_id": f"PB1-REV-{review_number:03d}",
                    "mother_id": mother_id,
                    "task_type": "fixed_plan_review",
                    "stratum": stratum,
                    "difficulty": difficulty,
                }
            )
            review_number += 1
        repairs.append(
            {
                "sample_id": f"PB1-FIX-{repair_number:03d}",
                "mother_id": mother_id,
                "task_type": "fixed_plan_repair",
                "stratum": repair[0],
                "difficulty": repair[1],
            }
        )
        goals.append(
            {
                "sample_id": f"PB1-GOAL-{goal_number:03d}",
                "mother_id": mother_id,
                "task_type": "goal_to_terminal",
                "stratum": goal[0],
                "difficulty": goal[1],
            }
        )
        repair_number += 1
        goal_number += 1
    return reviews + repairs + goals


def quota_summary() -> dict[str, dict[str, int]]:
    slots = expected_sample_slots()
    return {
        "tasks": dict(Counter(row["task_type"] for row in slots)),
        "strata": dict(Counter(row["stratum"] for row in slots)),
        "difficulty": dict(Counter(row["difficulty"] for row in slots)),
    }
