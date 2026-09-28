#!/usr/bin/env python3
"""Select a result-blind, pivot-stratified wording-control pilot."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]


def _order_key(seed: int, mother_id: str) -> str:
    return hashlib.sha256(f"{seed}:{mother_id}".encode()).hexdigest()


def select_pilot(
    per_mother: dict[str, str],
    quotas: dict[str, int],
    *,
    seed: int,
) -> dict[str, Any]:
    grouped: dict[str, list[str]] = defaultdict(list)
    for mother_id, category in per_mother.items():
        grouped[category].append(mother_id)
    if set(grouped) != set(quotas):
        raise ValueError(
            f"pivot categories differ: data={sorted(grouped)} protocol={sorted(quotas)}"
        )
    selected = []
    for category, quota in quotas.items():
        candidates = sorted(grouped[category], key=lambda mother: _order_key(seed, mother))
        if len(candidates) < quota:
            raise ValueError(
                f"{category}: requested {quota} mothers, only {len(candidates)} available"
            )
        selected.extend(
            {"mother_id": mother_id, "pivot_category": category}
            for mother_id in candidates[:quota]
        )
    selected.sort(key=lambda row: row["mother_id"])
    return {
        "schema_version": "chemtriage_wording_control_selection_v1",
        "selection_seed": seed,
        "selection_uses_system_results": False,
        "mother_count": len(selected),
        "category_counts": dict(sorted(Counter(
            row["pivot_category"] for row in selected
        ).items())),
        "mothers": selected,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--protocol",
        type=Path,
        default=PROJECT / "ideas/jcim_wording_control_protocol_20260928.json",
    )
    parser.add_argument(
        "--construction-audit",
        type=Path,
        default=PROJECT / "results_public/h3_heldout_r1/benchmark_construction_audit.json",
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        protocol = json.loads(args.protocol.read_text(encoding="utf-8"))
        audit = json.loads(args.construction_audit.read_text(encoding="utf-8"))
        if protocol.get("status") != "frozen_before_controlled_rewriting":
            raise ValueError("wording-control protocol is not frozen")
        report = select_pilot(
            (audit.get("pivot_categories") or {}).get("per_mother") or {},
            (protocol.get("pilot") or {}).get("category_quotas") or {},
            seed=int((protocol.get("pilot") or {})["selection_seed"]),
        )
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        print(f"wording_control_selection=blocked\n{exc}")
        return 2
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
