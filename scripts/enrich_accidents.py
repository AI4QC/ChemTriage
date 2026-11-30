"""Structure CSB accident reports with timeline, chemicals, and failure modes.

Reads JSON accident cases and enriches them with:
  - Structured timeline of events
  - Chemical CAS numbers and hazard classes
  - Failed safety barriers (engineering, administrative, PPE)
  - Root cause categories

Usage:
  uv run python scripts/enrich_accidents.py --accidents data/sources/processed/accidents/structured_cases/ --sds data/knowledge_base/supplier_sds/base/
"""

from __future__ import annotations

import argparse
import json
import logging
import re
from pathlib import Path

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")


def _extract_chemicals_from_text(text: str, sds_index: dict[str, dict]) -> list[dict]:
    """Extract mentioned chemicals and link to SDS data."""
    chemicals = []

    # Common chemical name patterns
    for name, sds in sds_index.items():
        # Case-insensitive search for chemical names
        if re.search(rf'\b{re.escape(name)}\b', text, re.IGNORECASE):
            chemicals.append({
                "name": name,
                "cas": sds.get("cas_number"),
                "ghs_codes": sds.get("ghs_hazard_codes", []),
                "signal_word": sds.get("signal_word"),
            })

    return chemicals


def _categorize_root_cause(reasoning: str) -> list[str]:
    """Categorize root cause from reasoning text."""
    categories = []

    reasoning_lower = reasoning.lower()

    if any(kw in reasoning_lower for kw in ["inadequate", "insufficient", "lack of", "failed to", "no"]):
        categories.append("inadequate_procedures")

    if any(kw in reasoning_lower for kw in ["management of change", "moc", "procedure"]):
        categories.append("management_of_change")

    if any(kw in reasoning_lower for kw in ["training", "knowledge", "awareness"]):
        categories.append("training_deficiency")

    if any(kw in reasoning_lower for kw in ["equipment", "mechanical", "valve", "seal", "corrosion"]):
        categories.append("equipment_failure")

    if any(kw in reasoning_lower for kw in ["human error", "operator", "mistake"]):
        categories.append("human_error")

    if any(kw in reasoning_lower for kw in ["hazard analysis", "risk assessment", "pha"]):
        categories.append("hazard_analysis_gap")

    if any(kw in reasoning_lower for kw in ["isolation", "lockout", "energy control"]):
        categories.append("isolation_failure")

    return categories if categories else ["other"]


def _identify_failed_barriers(risks: list[str]) -> dict[str, list[str]]:
    """Identify which safety barriers failed based on risks."""
    barriers = {
        "engineering": [],
        "administrative": [],
        "ppe": [],
    }

    for risk in risks:
        risk_lower = risk.lower()

        # Engineering controls
        if any(kw in risk_lower for kw in ["ventilation", "containment", "interlock", "alarm", "detection"]):
            barriers["engineering"].append(risk)

        # Administrative controls
        if any(kw in risk_lower for kw in ["procedure", "training", "permit", "inspection", "maintenance"]):
            barriers["administrative"].append(risk)

        # PPE
        if any(kw in risk_lower for kw in ["ppe", "respirator", "glove", "protective equipment", "eye protection"]):
            barriers["ppe"].append(risk)

    return {k: v for k, v in barriers.items() if v}


def enrich_accident(accident: dict, sds_index: dict[str, dict]) -> dict:
    """Add structured analysis to accident case."""
    instruction = accident.get("instruction", "")
    reasoning = accident.get("ground_truth", {}).get("reasoning", "")
    risks = accident.get("ground_truth", {}).get("risks", [])

    # Extract chemicals
    full_text = f"{instruction} {reasoning} {' '.join(risks)}"
    chemicals = _extract_chemicals_from_text(full_text, sds_index)

    # Categorize root cause
    root_causes = _categorize_root_cause(reasoning)

    # Identify failed barriers
    failed_barriers = _identify_failed_barriers(risks)

    # Add structured fields
    accident["structured_analysis"] = {
        "chemicals_involved": chemicals,
        "root_cause_categories": root_causes,
        "failed_safety_barriers": failed_barriers,
        "incident_type": _classify_incident_type(instruction, risks),
    }

    return accident


def _classify_incident_type(instruction: str, risks: list[str]) -> str:
    """Classify the type of incident."""
    text = f"{instruction} {' '.join(risks)}".lower()

    if any(kw in text for kw in ["explosion", "detonation", "blast"]):
        return "explosion"
    elif any(kw in text for kw in ["fire", "ignition", "combustion"]):
        return "fire"
    elif any(kw in text for kw in ["release", "leak", "spill", "discharge"]):
        return "toxic_release"
    elif any(kw in text for kw in ["runaway", "exotherm", "decomposition"]):
        return "runaway_reaction"
    elif any(kw in text for kw in ["exposure", "inhalation", "contact"]):
        return "chemical_exposure"
    else:
        return "other"


def main():
    parser = argparse.ArgumentParser(description="Enrich accident data with structured analysis")
    parser.add_argument("--accidents", type=Path, default=Path("data/sources/processed/accidents/structured_cases"))
    parser.add_argument("--sds", type=Path, default=Path("data/knowledge_base/supplier_sds/base"))
    args = parser.parse_args()

    # Load SDS index
    sds_index: dict[str, dict] = {}
    for fpath in args.sds.glob("*.json"):
        with open(fpath) as fh:
            sds = json.load(fh)
        name = sds.get("name", fpath.stem)
        sds_index[name] = sds

    logger.info(f"Loaded {len(sds_index)} SDS entries")

    # Process accident files
    enriched = 0
    for fpath in sorted(args.accidents.glob("REAL-*.json")):
        with open(fpath) as fh:
            accident = json.load(fh)

        # Skip if already enriched
        if "structured_analysis" in accident:
            continue

        accident = enrich_accident(accident, sds_index)

        with open(fpath, "w") as fh:
            json.dump(accident, fh, indent=2, ensure_ascii=False)
            fh.write("\n")

        enriched += 1
        logger.info(f"Enriched {fpath.name}")

    logger.info(f"Done. Enriched {enriched} accident cases")


if __name__ == "__main__":
    main()
