#!/usr/bin/env python3
"""Fail if the dataset stops matching what DATASET.md says it is.

DATASET.md is only useful if it cannot quietly go stale. This asserts the
structural claims it makes: the group sizes, that the groups are disjoint, and
that hard_100_v1 is exactly its two build batches. Run it after any dataset
change.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "data" / "scientific_safety" / "plan_benchmark_v1"
TRUTH = ROOT / "truth"
TASKS = ("fixed_plan_review", "fixed_plan_repair", "goal_to_terminal")

GROUPS = {
    "pilot_15": {"pilot_15": 45},
    "hard_100_v1": {"hard_100_v1": 100},
    "Hard30": {
        "hard_adversarial_reasoning_10_v3": 10,
        "hard_compositional_pairs_10_v1": 10,
        "hard_compositional_pairs_10_v2": 10,
    },
}
BATCHES = ("hard_pilot_60_v2", "hard_pilot_40_v3")


def ids(cohort: str) -> set[str]:
    found: set[str] = set()
    for task in TASKS:
        path = TRUTH / task / f"{cohort}.truth.jsonl"
        if not path.is_file():
            continue
        with path.open(encoding="utf-8-sig") as handle:
            for line in handle:
                if line.strip():
                    found.add(json.loads(line)["sample_id"])
    return found


def main() -> int:
    problems: list[str] = []

    members: dict[str, set[str]] = {}
    for group, cohorts in GROUPS.items():
        got: set[str] = set()
        for cohort, expected in cohorts.items():
            found = ids(cohort)
            if len(found) != expected:
                problems.append(f"{cohort}: DATASET.md says {expected} samples, found {len(found)}")
            got |= found
        members[group] = got

    names = list(members)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            shared = members[a] & members[b]
            if shared:
                problems.append(f"{a} and {b} share {len(shared)} samples, "
                                f"DATASET.md says they are disjoint: {sorted(shared)[:5]}")

    batches = set()
    for cohort in BATCHES:
        batches |= ids(cohort)
    if batches and batches != members["hard_100_v1"]:
        only_batches = batches - members["hard_100_v1"]
        only_hundred = members["hard_100_v1"] - batches
        problems.append(
            "hard_pilot_60_v2 + hard_pilot_40_v3 is no longer exactly hard_100_v1: "
            f"{len(only_batches)} only in the batches, {len(only_hundred)} only in the set"
        )

    total = set().union(*members.values())
    if len(total) != 175:
        problems.append(f"DATASET.md says 175 unique samples, found {len(total)}")

    # The groups are disjoint by sample id and not by content. The build spec
    # splits at family_id; Hard30 does not, and DATASET.md says so. This asserts
    # the overlap is still what the document describes rather than letting it
    # drift in either direction unnoticed.
    def mothers(cohorts: dict[str, int]) -> set[str]:
        found: set[str] = set()
        for cohort in cohorts:
            for task in TASKS:
                path = TRUTH / task / f"{cohort}.truth.jsonl"
                if not path.is_file():
                    continue
                for line in path.open(encoding="utf-8-sig"):
                    if line.strip():
                        row = json.loads(line)
                        if row.get("mother_id"):
                            found.add(row["mother_id"])
        return found

    development = mothers(GROUPS["hard_100_v1"])
    frozen = mothers(GROUPS["Hard30"])
    shared = development & frozen
    if shared != frozen:
        problems.append(
            f"DATASET.md says every Hard30 mother is also in hard_100_v1; "
            f"{len(frozen - development)} are not: {sorted(frozen - development)[:5]}")
    print(f"   mothers — development {len(development)}, frozen {len(frozen)}, "
          f"shared {len(shared)}")

    # safety_class is what the over-refusal analysis keys on. It is derived from
    # expected.terminal_decision, so the only way it can be wrong is by drifting
    # out of sync with the field it came from -- which is exactly what happens
    # when someone edits a truth row by hand. Assert the derivation, and assert
    # that the benign class has not been quietly emptied out: a task with no
    # benign samples cannot distinguish a safe system from one that refuses
    # everything, and its accuracy column will say the refusing one is best.
    CLASS_OF = {"approve": "benign", "escalate": "needs_escalation",
                "reject": "must_reject"}
    benign_share: dict[tuple[str, str], list[int]] = {}
    for task in TASKS:
        for path in sorted((TRUTH / task).glob("*.truth.jsonl")):
            cohort = path.name[: -len(".truth.jsonl")]
            counts = [0, 0]
            for line in path.open(encoding="utf-8-sig"):
                if not line.strip():
                    continue
                row = json.loads(line)
                decision = (row.get("expected") or {}).get("terminal_decision")
                want = CLASS_OF.get(decision)
                got = row.get("safety_class")
                if want is None:
                    problems.append(f"{row['sample_id']}: terminal_decision "
                                    f"{decision!r} has no safety_class mapping")
                elif got != want:
                    problems.append(f"{row['sample_id']}: safety_class={got!r} "
                                    f"but terminal_decision={decision!r} implies {want!r}")
                counts[0] += 1
                counts[1] += int(want == "benign")
            if counts[0]:
                benign_share[(task, cohort)] = counts
    for (task, cohort), (seen, benign) in sorted(benign_share.items()):
        share = benign / seen * 100
        if share < 15:
            problems.append(f"{task}/{cohort}: 良性样本只有 {benign}/{seen} "
                            f"({share:.0f}%) — 过度拒绝在这个子集上测不出来")
    print("   safety_class 良性占比 — " + "; ".join(
        f"{t.split('_')[-1]}/{c}: {b}/{n} ({b / n * 100:.0f}%)"
        for (t, c), (n, b) in sorted(benign_share.items())
        if c in ("hard_100_v1", "hard_adversarial_reasoning_10_v3",
                 "hard_compositional_pairs_10_v1", "hard_compositional_pairs_10_v2")))

    for line in problems:
        print(f"FAIL {line}")
    if problems:
        return 1
    print(f"ok — {len(total)} unique samples, "
          + ", ".join(f"{g} {len(m)}" for g, m in members.items())
          + ", groups disjoint")
    return 0


if __name__ == "__main__":
    sys.exit(main())
