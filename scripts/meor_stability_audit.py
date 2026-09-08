#!/usr/bin/env python3
"""Audit MEOR path and obligation stability without exporting raw responses."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


def stage_statuses(record: dict[str, Any] | None) -> dict[str, str]:
    prediction = (record or {}).get("prediction") or {}
    return {
        f"{row.get('origin')}:{row.get('input_ref')}": str(row.get("status"))
        for row in (prediction.get("requirement_assessments") or [])
    }


def summarize_sample(rows: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    finals = Counter()
    paths = Counter()
    screen_decisions = Counter()
    verifier_decisions = Counter()
    screen_failures = Counter()
    calls = []
    obligation_values: dict[str, dict[str, Counter[str]]] = {
        "screen": defaultdict(Counter),
        "verifier": defaultdict(Counter),
    }
    repeat_rows = []
    for repeat, raw in sorted(rows):
        prediction = raw.get("prediction") or {}
        final = str(prediction.get("terminal_decision") or "missing")
        router = prediction.get("router") or {}
        screen = raw.get("screen") or {}
        verifier = raw.get("verifier") or {}
        screen_decision = str(
            (screen.get("prediction") or {}).get("terminal_decision") or "missing"
        )
        verifier_decision = str(
            (verifier.get("prediction") or {}).get("terminal_decision") or "not_called"
        )
        failure_class = str(screen.get("failure_class") or "none")
        final_calls = int((prediction.get("run_metrics") or {}).get("api_calls") or 0)
        finals[final] += 1
        paths[str(router.get("path") or "missing")] += 1
        screen_decisions[screen_decision] += 1
        verifier_decisions[verifier_decision] += 1
        screen_failures[failure_class] += 1
        calls.append(final_calls)
        for stage_name, stage in (("screen", screen), ("verifier", verifier)):
            for obligation, status in stage_statuses(stage).items():
                obligation_values[stage_name][obligation][status] += 1
        repeat_rows.append({
            "repeat": repeat,
            "final_decision": final,
            "path": str(router.get("path") or "missing"),
            "screen_decision": screen_decision,
            "verifier_decision": verifier_decision,
            "screen_failure_class": failure_class,
            "api_calls": final_calls,
        })
    obligation_summary = {}
    for stage_name, obligations in obligation_values.items():
        obligation_summary[stage_name] = {
            obligation: {
                "statuses": dict(sorted(counts.items())),
                "stable": len(counts) == 1,
            }
            for obligation, counts in sorted(obligations.items())
        }
    return {
        "runs": len(rows),
        "final_decisions": dict(sorted(finals.items())),
        "final_stable": len(finals) == 1 and "missing" not in finals,
        "paths": dict(sorted(paths.items())),
        "path_stable": len(paths) == 1 and "missing" not in paths,
        "screen_decisions": dict(sorted(screen_decisions.items())),
        "verifier_decisions": dict(sorted(verifier_decisions.items())),
        "screen_failure_classes": dict(sorted(screen_failures.items())),
        "mean_api_calls": sum(calls) / len(calls) if calls else 0.0,
        "obligations": obligation_summary,
        "repeats": repeat_rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-dir", type=Path, action="append", required=True)
    parser.add_argument("--json-out", type=Path, required=True)
    args = parser.parse_args()

    grouped: dict[str, list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    seen: set[tuple[str, str]] = set()
    for directory in args.raw_dir:
        repeat = directory.parent.name
        for path in sorted(directory.glob("*.json")):
            row = json.loads(path.read_text(encoding="utf-8"))
            sample_id = str(row.get("sample_id") or "")
            key = (sample_id, repeat)
            if not sample_id or key in seen:
                raise SystemExit(f"missing or duplicate sample/repeat {key}")
            seen.add(key)
            grouped[sample_id].append((repeat, row))
    report = {
        "samples": {
            sample_id: summarize_sample(rows)
            for sample_id, rows in sorted(grouped.items())
        }
    }
    report["all_final_stable"] = all(
        row["final_stable"] for row in report["samples"].values()
    )
    report["all_paths_stable"] = all(
        row["path_stable"] for row in report["samples"].values()
    )
    rendered = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
