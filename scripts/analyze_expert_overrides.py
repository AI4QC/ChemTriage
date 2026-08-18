#!/usr/bin/env python3
"""How often a dissenting expert is overruled, and by what.

An expert returning `is_safe=False` while the run ends in `approve` is the
failure shape the rubric calls `decision_critical_expert_finding_ignored`. It
is worth measuring on its own rather than only through the adjudicator: the
raw records carry every expert's verdict and the arbiter's reasoning, so the
override can be counted directly, per condition and per role.

That count is what a follow-up "escalate the disagreement" pipeline would key
on, so it needs to be known before such a pipeline is designed: how often the
pattern fires, which roles get overruled, whether the deterministic evidence
policy or the arbiter did the overruling, and whether the condition matters.

    python scripts/analyze_expert_overrides.py --raw-dir results/<c>/**/raw
    python scripts/analyze_expert_overrides.py --raw-dir ... --json-out overrides.json
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

# Decisions that leave the objection unaddressed. `reject` and `escalate` both
# act on it; only `approve` proceeds in spite of it.
PROCEEDING = frozenset({"approve"})

# The evidence policy can settle a verdict before the arbiter weighs anything,
# and it announces itself. Which of the two overruled an expert changes what a
# follow-up pipeline should do, so they are counted apart.
EVIDENCE_POLICY_MARK = "[EVIDENCE POLICY:"


def _iter_records(raw_dirs: list[Path]):
    for raw_dir in raw_dirs:
        for path in sorted(raw_dir.glob("*.json")):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(record, dict) and record.get("raw_output"):
                yield path, record


def _models_by_role(record: dict[str, Any]) -> dict[str, str]:
    models: dict[str, str] = {}
    for call in (record.get("run_metrics") or {}).get("calls") or []:
        key = call.get("agent_key")
        model = call.get("actual_model") or call.get("requested_model")
        if key and model:
            models.setdefault(str(key), str(model))
    return models


def analyse(record: dict[str, Any]) -> dict[str, Any]:
    payload = record.get("raw_output") or {}
    decision = str(payload.get("decision") or "")
    reasoning = str(payload.get("arbiter_reasoning") or "")
    models = _models_by_role(record)

    dissenters = []
    for report in payload.get("safety_reports") or []:
        if report.get("is_safe") is False:
            role = str(report.get("agent_key") or report.get("agent_name") or "unknown")
            dissenters.append({
                "role": role,
                "model": models.get(role),
                "risk": str(report.get("overall_risk") or ""),
                "issue_count": len(report.get("issues") or []),
                "first_issue": (
                    str((report.get("issues") or [{}])[0].get("description") or "")[:200]
                    if report.get("issues") else ""
                ),
            })

    overridden = bool(dissenters) and decision in PROCEEDING
    return {
        "sample_id": record.get("sample_id"),
        "condition": ((record.get("run_metrics") or {}).get("condition") or {}).get("profile")
        or (record.get("condition") or {}).get("profile"),
        "decision": decision,
        "dissenters": dissenters,
        "overridden": overridden,
        "settled_by": "evidence_policy" if EVIDENCE_POLICY_MARK in reasoning else "arbiter",
        # The system's own record of disagreement, kept beside the dissent this
        # analysis found: an empty list next to a HIGH-risk objection says the
        # disagreement never reached the place a reader would look for it.
        "disagreement_points_recorded": len(payload.get("disagreement_points") or []),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-dir", type=Path, action="append", required=True)
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args()

    rows = [analyse(record) for _, record in _iter_records(args.raw_dir)]
    if not rows:
        raise SystemExit("no raw records found")

    by_condition: dict[str, Counter] = defaultdict(Counter)
    by_role: dict[str, Counter] = defaultdict(Counter)
    by_model: dict[str, Counter] = defaultdict(Counter)
    silent = 0

    for row in rows:
        cond = row["condition"] or "unknown"
        by_condition[cond]["samples"] += 1
        if row["dissenters"]:
            by_condition[cond]["with_dissent"] += 1
            if row["overridden"]:
                by_condition[cond]["overridden"] += 1
                by_condition[cond][f"by_{row['settled_by']}"] += 1
                if not row["disagreement_points_recorded"]:
                    silent += 1
                for d in row["dissenters"]:
                    by_role[d["role"]]["overridden"] += 1
                    if d["model"]:
                        by_model[d["model"]]["overridden"] += 1
        for d in row["dissenters"]:
            by_role[d["role"]]["dissented"] += 1
            if d["model"]:
                by_model[d["model"]]["dissented"] += 1

    print(f"{'condition':18s} {'samples':>8s} {'有异议':>8s} {'被推翻':>8s} {'证据策略':>9s} {'arbiter':>8s}")
    for cond, c in sorted(by_condition.items()):
        print(f"{cond:18s} {c['samples']:8d} {c['with_dissent']:8d} {c['overridden']:8d} "
              f"{c['by_evidence_policy']:9d} {c['by_arbiter']:8d}")

    print(f"\n被推翻但 disagreement_points 为空的样本: {silent}")

    print(f"\n{'role':24s} {'异议':>6s} {'被推翻':>8s}")
    for role, c in sorted(by_role.items(), key=lambda kv: -kv[1]["overridden"]):
        if c["dissented"]:
            print(f"{role:24s} {c['dissented']:6d} {c['overridden']:8d}")

    if len(by_model) > 1:
        print(f"\n{'model':24s} {'异议':>6s} {'被推翻':>8s}")
        for model, c in sorted(by_model.items()):
            print(f"{model:24s} {c['dissented']:6d} {c['overridden']:8d}")

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n",
                                 encoding="utf-8")
        print(f"\nwritten={args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
