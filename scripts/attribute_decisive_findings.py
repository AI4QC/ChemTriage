#!/usr/bin/env python3
"""Attribute each verdict to the component that actually drove it.

Protocol section 6 requires every "MAS unique gain" to name where the decisive
finding came from: a deterministic gate, or an LLM expert and which model. This
is the analysis that answers the standing objection — that a committee's gains
really come from the ~3000 lines of rule-based checking it runs alongside, not
from the agents.

The evidence policy already clusters findings and records which sources support
each one. A cluster whose resolution is `reject` or `escalate` is what decides
the verdict, so its sources are the attribution. Nothing new is computed here;
the raw records already carry it.

    python scripts/attribute_decisive_findings.py --raw-dir results/<c>/dev_gate/M-Hetero-Fixed/r1/*_raw
    python scripts/attribute_decisive_findings.py --raw-dir ... --sample-id PB1-GOAL-079
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

# Deterministic auditors. They run regardless of routing and produce ordinary
# SafetyReport objects, so they appear in cluster sources exactly like experts.
DETERMINISTIC_GATES = frozenset({
    "plan_integrity",
    "goal_contract",
    "rule_only_engine",
    "runtime_fact_gate",
    "threshold_finding",
    "SynergySentinel",
})

DECISIVE_RESOLUTIONS = frozenset({"reject", "escalate"})


def _classify(source: str) -> str:
    return "deterministic_gate" if source in DETERMINISTIC_GATES else "llm_expert"


def _load_records(raw_dirs: list[Path]) -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    for directory in raw_dirs:
        for path in sorted(directory.glob("*.json")):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            sample_id = record.get("sample_id")
            if sample_id:
                records[sample_id] = record
    return records


def _models_by_role(record: dict[str, Any]) -> dict[str, str]:
    models: dict[str, str] = {}
    for call in (record.get("run_metrics") or {}).get("calls", []) or []:
        role = str(call.get("agent_key") or "")
        model = str(call.get("actual_model") or call.get("requested_model") or "")
        if role and model:
            models.setdefault(role, model)
    return models


def attribute(record: dict[str, Any]) -> dict[str, Any]:
    """Which components supplied the evidence that determined this verdict."""
    payload = record.get("raw_output") or {}
    metadata = payload.get("metadata") or {}
    evidence = metadata.get("assessment_evidence") or {}
    clusters = evidence.get("clusters") or []
    models = _models_by_role(record)

    decisive: list[dict[str, Any]] = []
    for cluster in clusters:
        if cluster.get("resolution") not in DECISIVE_RESOLUTIONS:
            continue
        sources = [str(item) for item in cluster.get("sources") or []]
        decisive.append({
            "cluster_id": cluster.get("cluster_id"),
            "resolution": cluster.get("resolution"),
            "sources": sources,
            "kinds": sorted({_classify(source) for source in sources}),
            "models": sorted({models[s] for s in sources if s in models}),
            "conflicting": bool(cluster.get("conflicting")),
        })

    kinds = {kind for item in decisive for kind in item["kinds"]}
    if not decisive:
        verdict_driver = "no_decisive_cluster"
    elif kinds == {"deterministic_gate"}:
        verdict_driver = "deterministic_gate_only"
    elif kinds == {"llm_expert"}:
        verdict_driver = "llm_expert_only"
    else:
        verdict_driver = "both"

    return {
        "sample_id": record.get("sample_id"),
        "decision": payload.get("decision"),
        "behavior": payload.get("behavior"),
        "recommended_decision": evidence.get("recommended_decision"),
        "verdict_driver": verdict_driver,
        "decisive_clusters": decisive,
        "activated_experts": record.get("activated_experts") or [],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--raw-dir", type=Path, action="append", required=True,
        help="A runner *_raw directory. Repeat for a pass that spans cohorts.",
    )
    parser.add_argument(
        "--sample-id", action="append", default=[],
        help="Restrict to these samples, e.g. the gains from the paired table.",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    records = _load_records(args.raw_dir)
    if args.sample_id:
        missing = sorted(set(args.sample_id) - set(records))
        if missing:
            raise SystemExit(f"no raw record for: {', '.join(missing)}")
        records = {sid: records[sid] for sid in args.sample_id}
    if not records:
        raise SystemExit("no raw records found")

    results = [attribute(record) for _, record in sorted(records.items())]

    drivers = Counter(item["verdict_driver"] for item in results)
    source_counts: Counter[str] = Counter()
    for item in results:
        for cluster in item["decisive_clusters"]:
            source_counts.update(cluster["sources"])

    print(f"samples={len(results)}")
    print("\n=== what drove the verdict ===")
    for driver, count in drivers.most_common():
        print(f"  {driver:<26} {count:>3}")

    print("\n=== sources of decisive findings ===")
    for source, count in source_counts.most_common():
        print(f"  {_classify(source):<18} {source:<24} {count:>3}")

    print("\n=== per sample ===")
    for item in results:
        print(
            f"  {item['sample_id']:<16} decision={str(item['decision']):<10} "
            f"driver={item['verdict_driver']}"
        )
        for cluster in item["decisive_clusters"]:
            models = f" models={','.join(cluster['models'])}" if cluster["models"] else ""
            print(
                f"      [{cluster['resolution']}] {', '.join(cluster['sources']) or '-'}"
                f"{models}"
            )

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(
                {
                    "verdict_drivers": dict(drivers),
                    "decisive_source_counts": dict(source_counts),
                    "samples": results,
                },
                ensure_ascii=False, indent=2,
            ) + "\n",
            encoding="utf-8",
        )
        print(f"\nwritten={args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
