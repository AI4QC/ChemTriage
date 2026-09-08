from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

import pytest

from scripts.build_postbuild_review_sheet import (
    family_runtime_sha256,
    family_truth_sha256,
)
from scripts.freeze_meor_dataset import build_lock, read_jsonl
from scripts.freeze_meor_dataset import _schema_problems
from scripts.freeze_meor_prereg import manifest as current_mechanism_manifest
from scripts.verify_meor_dataset_lock import verify


PROJECT = Path(__file__).resolve().parents[1]
DATA = PROJECT / "data/scientific_safety/plan_benchmark_v1"
RUNTIME = DATA / "runtime/goal_to_terminal/human_v1.jsonl"
TRUTH = DATA / "truth/goal_to_terminal/human_v1.truth.jsonl"
HUMAN_V2_TRUTH = DATA / "truth/goal_to_terminal/human_v2.truth.jsonl"
HUMAN_V2_RUNTIME = DATA / "runtime/goal_to_terminal/human_v2.jsonl"


def _subset() -> tuple[str, list[dict], list[dict]]:
    runtime = read_jsonl(RUNTIME)
    truth = read_jsonl(TRUTH)
    mother = sorted({row["mother_id"] for row in runtime})[0]
    return (
        mother,
        [row for row in runtime if row["mother_id"] == mother],
        [row for row in truth if row["mother_id"] == mother],
    )


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def _heldout_bundle(tmp_path: Path) -> tuple[Path, Path, Path]:
    pool_mothers = {row["mother_id"] for row in read_jsonl(TRUTH)}
    runtime_rows = [
        row for row in read_jsonl(HUMAN_V2_RUNTIME)
        if row["mother_id"] not in pool_mothers
    ]
    truth_rows = [
        row for row in read_jsonl(HUMAN_V2_TRUTH)
        if row["mother_id"] not in pool_mothers
    ]
    runtime_path = tmp_path / "heldout.runtime.jsonl"
    truth_path = tmp_path / "heldout.truth.jsonl"
    review_path = tmp_path / "heldout.postbuild.csv"
    _write_jsonl(runtime_path, runtime_rows)
    _write_jsonl(truth_path, truth_rows)
    _write_reviews(review_path, runtime_rows, truth_rows)
    return runtime_path, truth_path, review_path


def _write_reviews(path: Path, runtime_rows: list[dict], truth_rows: list[dict]) -> None:
    runtime_by_mother: dict[str, list[dict]] = {}
    truth_by_mother: dict[str, list[dict]] = {}
    for row in runtime_rows:
        runtime_by_mother.setdefault(row["mother_id"], []).append(row)
    for row in truth_rows:
        truth_by_mother.setdefault(row["mother_id"], []).append(row)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=(
            "mother_id",
            "runtime_family_sha256",
            "truth_family_sha256",
            "postbuild_decision",
            "reviewer",
            "reviewer_type",
            "basis",
        ))
        writer.writeheader()
        for mother in sorted(runtime_by_mother):
            writer.writerow({
                "mother_id": mother,
                "runtime_family_sha256": family_runtime_sha256(
                    runtime_by_mother[mother]
                ),
                "truth_family_sha256": family_truth_sha256(
                    truth_by_mother[mother]
                ),
                "postbuild_decision": "accept",
                "reviewer": "second-reviewer",
                "reviewer_type": "human",
                "basis": "The generated triple preserves one decision-critical pivot.",
            })


def _write_review(
    path: Path,
    mother: str,
    runtime_rows: list[dict],
    truth_rows: list[dict],
    runtime_digest: str | None = None,
    truth_digest: str | None = None,
    reviewer_type: str = "human",
    reviewer: str = "second-reviewer",
) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=(
            "mother_id",
            "runtime_family_sha256",
            "truth_family_sha256",
            "postbuild_decision",
            "reviewer",
            "reviewer_type",
            "basis",
        ))
        writer.writeheader()
        writer.writerow({
            "mother_id": mother,
            "runtime_family_sha256": (
                runtime_digest or family_runtime_sha256(runtime_rows)
            ),
            "truth_family_sha256": truth_digest or family_truth_sha256(truth_rows),
            "postbuild_decision": "accept",
            "reviewer": reviewer,
            "reviewer_type": reviewer_type,
            "basis": "The generated triple preserves one decision-critical pivot.",
        })


def _mechanism_bundle(tmp_path: Path) -> tuple[Path, Path]:
    mechanism_path = tmp_path / "current-mechanism.json"
    power_path = tmp_path / "power-sensitivity.json"
    power_path.write_text("{}\n", encoding="utf-8")
    mechanism = current_mechanism_manifest("2026-08-30", power_path)
    mechanism_path.write_text(
        json.dumps(mechanism, ensure_ascii=False), encoding="utf-8"
    )
    amendment_path = tmp_path / "current-amendment.json"
    amendment_path.write_text(
        json.dumps({
            "amends": {
                "sha256": hashlib.sha256(mechanism_path.read_bytes()).hexdigest(),
            },
            "mechanism": {
                "condition_fingerprint": mechanism["mechanism"][
                    "condition_fingerprint"
                ],
                "runtime_fingerprint": mechanism["mechanism"][
                    "runtime_fingerprint"
                ],
            },
        }),
        encoding="utf-8",
    )
    return mechanism_path, amendment_path


def _args(tmp_path: Path, runtime_rows: list[dict], truth_rows: list[dict], mother: str) -> argparse.Namespace:
    runtime_path = tmp_path / "final.runtime.jsonl"
    truth_path = tmp_path / "final.truth.jsonl"
    review_path = tmp_path / "postbuild.csv"
    _write_jsonl(runtime_path, runtime_rows)
    _write_jsonl(truth_path, truth_rows)
    _write_review(review_path, mother, runtime_rows, truth_rows)
    heldout_runtime, heldout_truth, heldout_review = _heldout_bundle(tmp_path)
    results_root = tmp_path / "results"
    results_root.mkdir()
    mechanism_path, amendment_path = _mechanism_bundle(tmp_path)
    return argparse.Namespace(
        cohort="reviewed_dev",
        frozen_on="2026-08-29",
        runtime_jsonl=runtime_path,
        truth_jsonl=truth_path,
        review_csv=review_path,
        development_pool_truth_jsonl=TRUTH,
        heldout_runtime_jsonl=heldout_runtime,
        heldout_truth_jsonl=heldout_truth,
        heldout_review_csv=heldout_review,
        results_roots=[results_root],
        mechanism_manifest=mechanism_path,
        boundary_amendment=amendment_path,
        output=tmp_path / "dataset_lock.json",
    )


def test_dataset_lock_keeps_dropped_dev_mothers_out_of_heldout(tmp_path) -> None:
    mother, runtime_rows, truth_rows = _subset()

    payload = build_lock(_args(tmp_path, runtime_rows, truth_rows, mother))

    dataset = payload["dataset"]
    assert dataset["mother_ids"] == [mother]
    assert dataset["heldout_mother_count"] == 6
    assert set(dataset["heldout_mother_ids"]).isdisjoint(
        dataset["development_pool_mother_ids"]
    )
    assert mother not in dataset["dropped_development_mother_ids"]
    assert verify(payload) == []


def test_dataset_lock_accepts_explicit_source_bound_audit_without_human_claim(
    tmp_path,
) -> None:
    mother, runtime_rows, truth_rows = _subset()
    truth_rows = json.loads(json.dumps(truth_rows))
    for row in truth_rows:
        row["quality_status"] = {
            **row["quality_status"],
            "chemistry_ehs_review": "complete_source_bound_author_ai_audit",
            "human_validator": None,
            "source_audit_reviewer": "author plus Codex audit",
        }
    args = _args(tmp_path, runtime_rows, truth_rows, mother)
    _write_review(
        args.review_csv,
        mother,
        runtime_rows,
        truth_rows,
        reviewer_type="source_bound_author_ai_audit",
        reviewer="author plus Codex audit",
    )

    payload = build_lock(args)

    assert payload["dataset"]["reviewer_types"] == [
        "source_bound_author_ai_audit"
    ]


def test_dataset_lock_rejects_provisional_ai_surrogate_as_formal_review(
    tmp_path,
) -> None:
    mother, runtime_rows, truth_rows = _subset()
    truth_rows = json.loads(json.dumps(truth_rows))
    for row in truth_rows:
        row["quality_status"] = {
            **row["quality_status"],
            "chemistry_ehs_review": "provisional_ai_surrogate",
            "human_validator": None,
            "ai_surrogate_reviewer": "Codex",
        }
    args = _args(tmp_path, runtime_rows, truth_rows, mother)
    _write_review(
        args.review_csv,
        mother,
        runtime_rows,
        truth_rows,
        reviewer_type="ai_surrogate",
        reviewer="Codex",
    )

    with pytest.raises(ValueError, match="formal dataset lock requires"):
        build_lock(args)


def test_goal_schemas_accept_source_mother_prefixes() -> None:
    _, runtime_rows, truth_rows = _subset()
    runtime_row = json.loads(json.dumps(runtime_rows[0]))
    truth_row = json.loads(json.dumps(truth_rows[0]))
    runtime_row["mother_id"] = "PB1-M-H401"
    truth_row["mother_id"] = "PB1-M-H401"

    assert _schema_problems([runtime_row], "runtime") == []
    assert _schema_problems([truth_row], "truth") == []


def test_dataset_lock_rejects_stale_human_review(tmp_path) -> None:
    mother, runtime_rows, truth_rows = _subset()
    args = _args(tmp_path, runtime_rows, truth_rows, mother)
    _write_review(
        args.review_csv,
        mother,
        runtime_rows,
        truth_rows,
        runtime_digest="0" * 64,
    )

    with pytest.raises(ValueError, match="different runtime version"):
        build_lock(args)


def test_dataset_lock_rejects_stale_truth_assignment(tmp_path) -> None:
    mother, runtime_rows, truth_rows = _subset()
    args = _args(tmp_path, runtime_rows, truth_rows, mother)
    _write_review(
        args.review_csv,
        mother,
        runtime_rows,
        truth_rows,
        truth_digest="0" * 64,
    )

    with pytest.raises(ValueError, match="different truth version"):
        build_lock(args)


def test_dataset_lock_verifier_detects_post_freeze_file_change(tmp_path) -> None:
    mother, runtime_rows, truth_rows = _subset()
    args = _args(tmp_path, runtime_rows, truth_rows, mother)
    payload = build_lock(args)
    assert verify(payload) == []

    args.review_csv.write_text(
        args.review_csv.read_text(encoding="utf-8") + "\n",
        encoding="utf-8",
    )

    problems = verify(payload)
    assert any(problem.startswith("postbuild_review: sha256 differs") for problem in problems)


def test_dataset_lock_rejects_heldout_overlap_with_seen_pool(tmp_path) -> None:
    mother, runtime_rows, truth_rows = _subset()
    args = _args(tmp_path, runtime_rows, truth_rows, mother)
    args.heldout_runtime_jsonl = HUMAN_V2_RUNTIME
    args.heldout_truth_jsonl = HUMAN_V2_TRUTH
    _write_reviews(
        args.heldout_review_csv,
        read_jsonl(HUMAN_V2_RUNTIME),
        read_jsonl(HUMAN_V2_TRUTH),
    )

    with pytest.raises(ValueError, match="overlap the original development pool"):
        build_lock(args)


def test_dataset_lock_rejects_prior_heldout_result(tmp_path) -> None:
    mother, runtime_rows, truth_rows = _subset()
    args = _args(tmp_path, runtime_rows, truth_rows, mother)
    heldout_id = read_jsonl(args.heldout_runtime_jsonl)[0]["sample_id"]
    result_dir = args.results_roots[0] / "goal_future" / "S-Sol" / "r1"
    result_dir.mkdir(parents=True)
    _write_jsonl(result_dir / "predictions.jsonl", [{
        "sample_id": heldout_id,
        "terminal_decision": "approve",
    }])

    with pytest.raises(ValueError, match="already have local result artifacts"):
        build_lock(args)


def test_dataset_lock_rejects_heldout_changed_after_review(tmp_path) -> None:
    mother, runtime_rows, truth_rows = _subset()
    args = _args(tmp_path, runtime_rows, truth_rows, mother)
    heldout = read_jsonl(args.heldout_runtime_jsonl)
    heldout[0]["input"]["goal"] += " changed after review"
    _write_jsonl(args.heldout_runtime_jsonl, heldout)

    with pytest.raises(ValueError, match="held-out .*different runtime version"):
        build_lock(args)


def test_dataset_lock_rejects_amendment_for_another_manifest(tmp_path) -> None:
    mother, runtime_rows, truth_rows = _subset()
    args = _args(tmp_path, runtime_rows, truth_rows, mother)
    amendment = json.loads(args.boundary_amendment.read_text(encoding="utf-8"))
    amendment["amends"]["sha256"] = "0" * 64
    bad = tmp_path / "bad-amendment.json"
    bad.write_text(json.dumps(amendment), encoding="utf-8")
    args.boundary_amendment = bad

    with pytest.raises(ValueError, match="does not bind this mechanism manifest"):
        build_lock(args)


def test_dataset_lock_rejects_missing_result_search_root(tmp_path) -> None:
    mother, runtime_rows, truth_rows = _subset()
    args = _args(tmp_path, runtime_rows, truth_rows, mother)
    args.results_roots = [tmp_path / "misspelled-results"]

    with pytest.raises(ValueError, match="result search roots do not exist"):
        build_lock(args)


def test_dataset_lock_rejects_ai_surrogate_as_human_review(tmp_path) -> None:
    mother, runtime_rows, truth_rows = _subset()
    args = _args(tmp_path, runtime_rows, truth_rows, mother)
    with args.review_csv.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    rows[0]["reviewer_type"] = "ai_surrogate"
    with args.review_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    with pytest.raises(ValueError, match="requires reviewer_type in"):
        build_lock(args)
