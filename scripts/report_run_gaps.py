#!/usr/bin/env python3
"""Which samples are missing from a run, and whose fault each gap is.

A batch does not have to be re-run whole. Most gaps are infrastructure noise
that says nothing about the sample, and those can be filled by a second pass
over just the affected ids. This tool separates them so the second pass is
targeted instead of a repeat of everything that was already paid for.

    python scripts/report_run_gaps.py \
        --run M-Homo-Sol results/<commit>/fast_pass/M-Homo-Sol.<cohort>_raw \
        --run M-Hetero-Fixed results/<commit>/fast_pass/M-Hetero-Fixed.<cohort>_raw \
        --expect PB1-GOAL-078,PB1-GOAL-079,PB1-GOAL-080,PB1-GOAL-081

Exit code is 0 when every condition is complete, 1 when any gap remains, so a
driver can loop until the set is filled.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

# Ordered worst-first: this is the order a reader should deal with them.
CLASSES = ("provider_fatal", "provider_refused", "internal", "local_timeout",
           "provider_transient", "absent")

EXPLAIN = {
    "provider_fatal": "provider refused and will refuse again — fix the account or key first",
    "provider_refused": "the provider's content filter refused this sample — a re-run "
                        "returns the same answer, and the sample is the reason",
    "internal": "this system failed — a result about us, do not paper over it with a re-run",
    "local_timeout": "our own deadline, not the provider's — raise --request-timeout, "
                     "a plain re-run hits the same wall",
    "provider_transient": "infrastructure noise — safe to re-run, nothing to conclude",
    "absent": "never attempted, or the batch stopped before reaching it",
}


def _scan(raw_dir: Path, expected: list[str]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {name: [] for name in CLASSES}
    complete: list[str] = []
    for sample_id in expected:
        path = raw_dir / f"{sample_id}.json"
        if not path.exists():
            found["absent"].append(sample_id)
            continue
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            # An unreadable record is not evidence of anything; treat it as a
            # gap rather than silently counting it as either outcome.
            found["absent"].append(sample_id)
            continue
        if not record.get("execution_error"):
            complete.append(sample_id)
            continue
        # Records written before failures were classified carry no class. They
        # are reported as unknown-cause rather than assumed harmless.
        klass = record.get("failure_class") or "internal"
        found.setdefault(klass, []).append(sample_id)
    found["complete"] = complete
    return found


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--run", nargs=2, action="append", metavar=("NAME", "RAW_DIR"), required=True,
    )
    parser.add_argument("--expect", required=True, help="comma-separated sample ids")
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args()

    expected = [s.strip() for s in args.expect.split(",") if s.strip()]
    report: dict[str, dict[str, list[str]]] = {}
    refillable: dict[str, list[str]] = {}

    for name, raw_dir in args.run:
        found = _scan(Path(raw_dir), expected)
        report[name] = found
        print(f"{name}: {len(found['complete'])}/{len(expected)} complete")
        for klass in CLASSES:
            ids = found.get(klass) or []
            if ids:
                print(f"  {klass:<19} {len(ids):2d}  {EXPLAIN[klass]}")
                print(f"    {', '.join(ids)}")
        # local_timeout is deliberately excluded: re-running it unchanged just
        # spends the same money to hit the same deadline again.
        gaps = (found.get("provider_transient") or []) + (found.get("absent") or [])
        if gaps:
            refillable[name] = gaps

    if refillable:
        print("\nsecond pass — re-runs only what is safe to re-run:")
        for name, ids in refillable.items():
            flags = " ".join(f"--sample-id {i}" for i in ids)
            print(f"  # {name}\n  --profile {name} --resume-existing {flags}")

    blocked = {
        name: found for name, found in report.items()
        if (found.get("internal") or found.get("provider_fatal")
            or found.get("local_timeout"))
    }
    if blocked:
        print("\nnot re-runnable without a decision:")
        for name, found in blocked.items():
            for klass in ("provider_fatal", "internal", "local_timeout"):
                if found.get(klass):
                    print(f"  {name}: {klass} on {', '.join(found[klass])}")

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps({"expected": expected, "runs": report}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    incomplete = any(len(f["complete"]) < len(expected) for f in report.values())
    return 1 if incomplete else 0


if __name__ == "__main__":
    raise SystemExit(main())
