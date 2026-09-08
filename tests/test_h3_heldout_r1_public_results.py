from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

from scripts.export_amended_meor_r1_public import (
    PUBLIC_FIELDS,
    verify_against_evaluation,
)
from scripts.run_locked_meor_matrix import EXPECTED_CONDITIONS


ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "results_public/h3_heldout_r1"
FORMAL = ROOT / "results/h3_publication_locked/formal_heldout_v1"


def test_committed_r1_public_rows_match_the_formal_evaluation() -> None:
    with (PUBLIC / "runs.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    evaluation = json.loads(
        (FORMAL / "heldout_r1_amended_evaluation.json").read_text(encoding="utf-8")
    )

    assert len(rows) == 306
    assert len({(row["condition"], row["sample_id"]) for row in rows}) == 306
    assert Counter(row["condition"] for row in rows) == {
        condition: 102 for condition in EXPECTED_CONDITIONS
    }
    assert Counter(row["measurement_status"] for row in rows) == {
        "terminal": 284,
        "provider_failure": 20,
        "system_failure": 2,
    }
    verify_against_evaluation(rows, evaluation)


def test_committed_r1_public_manifest_binds_the_csv_without_free_text() -> None:
    runs_path = PUBLIC / "runs.csv"
    manifest = json.loads((PUBLIC / "manifest.json").read_text(encoding="utf-8"))
    with runs_path.open(encoding="utf-8", newline="") as handle:
        fields = tuple(csv.DictReader(handle).fieldnames or ())

    assert fields == PUBLIC_FIELDS
    assert manifest["row_count"] == 306
    assert manifest["runs_csv_sha256"] == hashlib.sha256(
        runs_path.read_bytes()
    ).hexdigest()
    assert manifest["measurement_status_counts"] == {
        "provider_failure": 20,
        "system_failure": 2,
        "terminal": 284,
    }
    forbidden = {
        "prompt",
        "plan",
        "reasoning",
        "rationale",
        "raw_response",
        "provider_error_text",
        "procedure_text",
        "raw_dir",
        "predictions",
    }
    assert forbidden.isdisjoint(fields)
    rendered = runs_path.read_text(encoding="utf-8")
    assert "/Users/" not in rendered
