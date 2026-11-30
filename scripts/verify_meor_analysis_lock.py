#!/usr/bin/env python3
"""Verify the frozen development analysis consumed by held-out execution."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from verify_meor_dataset_lock import verify as verify_dataset_lock  # noqa: E402


def _resolve(path_text: str) -> Path:
    from study_paths import resolve_study_path

    return resolve_study_path(path_text, PROJECT)


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(payload: dict[str, Any]) -> list[str]:
    problems = []
    if payload.get("schema_version") != "meor_analysis_lock_v1":
        problems.append("unsupported analysis lock schema")
    if payload.get("status") != "development_analysis_frozen":
        problems.append("development analysis is not frozen")
    if not payload.get("development_code_head"):
        problems.append("development execution code head is missing")
    if not payload.get("analysis_code_head"):
        problems.append("analysis code head is missing")
    for group in ("inputs", "analysis_files"):
        for name, record in sorted((payload.get(group) or {}).items()):
            path = _resolve(str(record.get("path") or ""))
            if not path.is_file():
                problems.append(f"{group}/{name}: missing file {path}")
                continue
            actual = _hash(path)
            if actual != record.get("sha256"):
                problems.append(
                    f"{group}/{name}: sha256 differs: "
                    f"frozen={record.get('sha256')} current={actual}"
                )
    dataset_record = (payload.get("inputs") or {}).get("dataset_lock") or {}
    dataset_path = _resolve(str(dataset_record.get("path") or ""))
    if dataset_path.is_file():
        if _hash(dataset_path) != payload.get("dataset_lock_sha256"):
            problems.append("dataset lock identity differs from analysis lock")
        dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
        problems.extend(
            f"dataset: {problem}" for problem in verify_dataset_lock(dataset)
        )
    checks = payload.get("development_gate_checks") or {}
    if not checks or not all(checks.values()):
        problems.append("development gates are absent or did not all pass")
    parameters = payload.get("analysis_parameters") or {}
    if parameters.get("bootstrap_draws") != 10000 or parameters.get(
        "bootstrap_seed"
    ) != 20260830:
        problems.append("analysis parameters differ from the frozen contract")
    plan_record = (payload.get("inputs") or {}).get("development_plan") or {}
    plan_path = _resolve(str(plan_record.get("path") or ""))
    if plan_path.is_file():
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        if parameters.get("decision_thresholds") != plan.get("decision_thresholds"):
            problems.append("analysis decision thresholds differ from development plan")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    payload = json.loads(args.manifest.read_text(encoding="utf-8"))
    problems = verify(payload)
    print(json.dumps({
        "manifest": str(args.manifest),
        "status": "PASS" if not problems else "FAIL",
        "problems": problems,
    }, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
