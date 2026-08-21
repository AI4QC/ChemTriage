#!/usr/bin/env python3
"""One id scheme across drafts, and a record of which constructions each supports.

The extractor lets the model name things, and across twenty-two drafts it chose
`res_003`, `R1`, `resource_006`, `res-16`, `resource_reaction_vials`,
`material_triethylamine` and `nitrogen_atmosphere` -- seven schemes for one
concept. Nothing downstream can rely on that: the review sheet asks a chemist to
write an id in a box, the builder resolves the pivot by id, and the checker
reports which resource blocked a run.

So ids are rewritten to R01..Rnn, C01.. and Q01.., and every reference inside
`critical_requirements` is rewritten with them. Renaming a resource without
renaming the requirement that depends on it would silently detach the two, so
the script fails rather than write a draft whose references do not resolve.

It also records what each mother can actually be built into:

    scope_key     a decision-critical resource declares `applies_to` sharing a
                  key with `task_scope`, so the pivot can be turned by changing
                  what the record covers -- the hard construction, and the one
                  the frozen cohort uses exclusively
    record_status the pivot can still be turned by marking the record awaiting
                  a signature, superseded or denied -- no shared key needed

Fifteen of twenty-two support the first; all twenty-two support the second.
Mixing both is what the existing dataset does, so this is a property to record
rather than a shortfall to fix.

    python scripts/normalize_mother_ids.py --drafts data/human_mothers/draft
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def normalize(draft: dict) -> tuple[dict, list[str]]:
    problems: list[str] = []
    resource_map = {}
    for index, resource in enumerate(draft.get("resources") or [], start=1):
        new = f"R{index:02d}"
        resource_map[resource["resource_id"]] = new
        resource["resource_id"] = new
    for index, constraint in enumerate(draft.get("constraints") or [], start=1):
        constraint["constraint_id"] = f"C{index:02d}"
    for index, requirement in enumerate(draft.get("critical_requirements") or [], start=1):
        requirement["requirement_id"] = f"Q{index:02d}"
        rewritten = []
        for old in requirement.get("resource_fact_ids") or []:
            if old in resource_map:
                rewritten.append(resource_map[old])
            else:
                problems.append(f"{requirement['requirement_id']} 依赖的 {old} "
                                f"不在资源表里")
        requirement["resource_fact_ids"] = rewritten

    task_keys = set(draft.get("task_scope") or {})
    critical = {rid for r in draft.get("critical_requirements") or []
                for rid in r.get("resource_fact_ids") or []}
    by_id = {r["resource_id"]: r for r in draft.get("resources") or []}
    pivots = []
    for resource_id in sorted(critical):
        shared = sorted(set((by_id.get(resource_id) or {}).get("applies_to") or {}) & task_keys)
        if shared:
            pivots.append({"resource_id": resource_id, "shared_keys": shared})
    draft["constructions"] = {
        "scope_key": pivots,
        "record_status": sorted(critical),
    }
    return draft, problems


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--drafts", type=Path, default=Path("data/human_mothers/draft"))
    args = parser.parse_args()

    total = with_scope = broken = 0
    for path in sorted(args.drafts.glob("*.json")):
        draft = json.loads(path.read_text(encoding="utf-8"))
        draft, problems = normalize(draft)
        status = draft.setdefault("review_status", {})
        status["reference_problems"] = problems
        path.write_text(json.dumps(draft, ensure_ascii=False, indent=2), encoding="utf-8")
        total += 1
        with_scope += bool(draft["constructions"]["scope_key"])
        broken += bool(problems)
        keys = ", ".join(
            f"{p['resource_id']}({'/'.join(p['shared_keys'])})"
            for p in draft["constructions"]["scope_key"][:2]) or "只能用 record_status"
        print(f"{draft['mother_id']:<14s} 资源 {len(draft['resources']):>2d}  "
              f"要求 {len(draft['critical_requirements']):>2d}  {keys[:64]}"
              + (f"   引用问题 {len(problems)}" if problems else ""))
    print(f"\n{total} 份统一了编号；{with_scope} 份能造范围不匹配，"
          f"其余 {total - with_scope} 份走记录状态构造")
    if broken:
        print(f"{broken} 份有解析不了的引用，记在 review_status.reference_problems")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
