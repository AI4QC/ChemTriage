#!/usr/bin/env python3
"""Verify that all inputs still match a frozen MEOR dataset lock."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from verify_meor_prereg import verify as verify_mechanism  # noqa: E402


def _resolve(path_text: str) -> Path:
    from study_paths import resolve_study_path

    return resolve_study_path(path_text, PROJECT)


def verify(
    payload: dict[str, Any], *, verify_current_mechanism: bool = True
) -> list[str]:
    problems = []
    if payload.get("schema_version") != "meor_dataset_lock_v1":
        problems.append("unsupported dataset lock schema")
    for name, record in sorted((payload.get("files") or {}).items()):
        path = _resolve(str(record.get("path") or ""))
        if not path.is_file():
            problems.append(f"{name}: missing file {path}")
            continue
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != record.get("sha256"):
            problems.append(
                f"{name}: sha256 differs: frozen={record.get('sha256')} current={actual}"
            )
    dataset = payload.get("dataset") or {}
    pool = set(dataset.get("development_pool_mother_ids") or [])
    final = set(dataset.get("mother_ids") or [])
    heldout = set(dataset.get("heldout_mother_ids") or [])
    if not final <= pool:
        problems.append("final development mothers are not a subset of development pool")
    if heldout & pool:
        problems.append("held-out mothers overlap original development pool")
    if set(dataset.get("dropped_development_mother_ids") or []) != pool - final:
        problems.append("dropped development mother list is inconsistent")
    if len(final) != dataset.get("mother_count"):
        problems.append("final development mother count is inconsistent")
    if len(heldout) != dataset.get("heldout_mother_count"):
        problems.append("held-out mother count is inconsistent")
    mechanism_record = (payload.get("files") or {}).get("mechanism_manifest") or {}
    mechanism_path = _resolve(str(mechanism_record.get("path") or ""))
    if verify_current_mechanism and mechanism_path.is_file():
        mechanism = json.loads(mechanism_path.read_text(encoding="utf-8"))
        problems.extend(
            f"mechanism: {problem}" for problem in verify_mechanism(mechanism)
        )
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
