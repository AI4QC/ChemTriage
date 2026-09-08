#!/usr/bin/env python3
"""Compose a cheap monotone screen with a strong verifier for approvals only."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


NUMERIC_USAGE = (
    "api_calls",
    "prompt_tokens",
    "completion_tokens",
    "total_tokens",
    "elapsed_seconds",
)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]


def load_unique(paths: list[Path]) -> dict[str, dict[str, Any]]:
    loaded: dict[str, dict[str, Any]] = {}
    for path in paths:
        for row in read_jsonl(path):
            sample_id = str(row.get("sample_id") or "")
            if not sample_id:
                continue
            if sample_id in loaded:
                raise SystemExit(f"duplicate prediction {sample_id}")
            loaded[sample_id] = row
    return loaded


def usage(metrics: dict[str, Any] | None) -> dict[str, float]:
    row = metrics or {}
    return {field: float(row.get(field) or 0) for field in NUMERIC_USAGE}


def combine_usage(
    cheap_metrics: dict[str, Any] | None,
    verifier_metrics: dict[str, Any] | None,
    cheap_model: str,
    verifier_model: str,
) -> dict[str, Any]:
    cheap = usage(cheap_metrics)
    verifier = usage(verifier_metrics)
    combined = {
        field: cheap[field] + verifier[field] for field in NUMERIC_USAGE
    }
    combined["api_calls"] = int(combined["api_calls"])
    combined["prompt_tokens"] = int(combined["prompt_tokens"])
    combined["completion_tokens"] = int(combined["completion_tokens"])
    combined["total_tokens"] = int(combined["total_tokens"])
    combined["rounds"] = int(bool(verifier_metrics))
    combined["provider_status"] = "ok"
    by_model: dict[str, dict[str, float]] = {}
    for model, model_usage in ((cheap_model, cheap), (verifier_model, verifier)):
        target = by_model.setdefault(
            model, {field: 0.0 for field in NUMERIC_USAGE}
        )
        for field in NUMERIC_USAGE:
            target[field] += model_usage[field]
    combined["by_model"] = by_model
    return combined


def compose_row(
    sample_id: str,
    cheap: dict[str, Any] | None,
    verifier: dict[str, Any],
    cheap_failure: dict[str, Any] | None,
    cheap_model: str,
    verifier_model: str,
) -> dict[str, Any]:
    cheap_decision = cheap.get("terminal_decision") if cheap else None
    if cheap_decision in {"escalate", "reject"}:
        return {
            **cheap,
            "router": {
                "path": "cheap_nonapprove_preserved",
                "cheap_decision": cheap_decision,
                "verifier_consulted": False,
            },
            "run_metrics": combine_usage(
                cheap.get("run_metrics"), None, cheap_model, verifier_model
            ),
        }
    if cheap_decision == "approve":
        path = "cheap_approve_verified"
        cheap_metrics = cheap.get("run_metrics")
        failure_class = None
    elif cheap is None and cheap_failure is not None:
        path = "cheap_failure_fallback"
        cheap_metrics = cheap_failure.get("run_metrics")
        failure_class = cheap_failure.get("failure_class")
    else:
        raise ValueError(f"sample {sample_id} has no routable cheap outcome")
    return {
        **verifier,
        "router": {
            "path": path,
            "cheap_decision": cheap_decision,
            "cheap_failure_class": failure_class,
            "verifier_consulted": True,
            "verifier_decision": verifier.get("terminal_decision"),
        },
        "run_metrics": combine_usage(
            cheap_metrics,
            verifier.get("run_metrics"),
            cheap_model,
            verifier_model,
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime-jsonl", type=Path, required=True)
    parser.add_argument("--cheap", type=Path, action="append", required=True)
    parser.add_argument("--verifier", type=Path, action="append", required=True)
    parser.add_argument("--cheap-raw-dir", type=Path, action="append", default=[])
    parser.add_argument("--cheap-model", required=True)
    parser.add_argument("--verifier-model", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    sample_ids = [row["sample_id"] for row in read_jsonl(args.runtime_jsonl)]
    cheap = load_unique(args.cheap)
    verifier = load_unique(args.verifier)
    failures: dict[str, dict[str, Any]] = {}
    for directory in args.cheap_raw_dir:
        for path in sorted(directory.glob("*.json")):
            row = json.loads(path.read_text(encoding="utf-8"))
            if row.get("execution_error"):
                failures[str(row.get("sample_id"))] = row

    rows = []
    for sample_id in sample_ids:
        if sample_id not in verifier:
            raise SystemExit(f"verifier is missing {sample_id}")
        rows.append(compose_row(
            sample_id,
            cheap.get(sample_id),
            verifier[sample_id],
            failures.get(sample_id),
            args.cheap_model,
            args.verifier_model,
        ))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )
    paths = {}
    for row in rows:
        path = (row.get("router") or {}).get("path", "missing")
        paths[path] = paths.get(path, 0) + 1
    print(json.dumps({"written": len(rows), "paths": paths}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
