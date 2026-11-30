"""Centralized project paths for datasets and data-backed knowledge bases."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def project_root() -> Path:
    """Return the repository root when running from source."""
    return Path(__file__).resolve().parents[2]


def data_root() -> Path:
    """Return the active data directory, with an env override for deployments."""
    env_dir = os.environ.get("CHEMTRIAGE_DATA_DIR")
    if env_dir:
        return Path(env_dir)
    return project_root() / "data"


DATA_ROOT = data_root()
KNOWLEDGE_BASE_DIR = DATA_ROOT / "knowledge_base"

LEGACY_500_SCENARIOS_DIR = DATA_ROOT / "historical_datasets" / "legacy_500" / "scenarios"
LEGACY_500_MOTHERS_DIR = DATA_ROOT / "historical_datasets" / "legacy_500" / "mothers"
LEGACY_CHEMHAZARD50_DIR = DATA_ROOT / "historical_datasets" / "legacy_chemhazard50"
LEGACY_ADVERSARIAL_PATH = DATA_ROOT / "historical_datasets" / "legacy_adversarial" / "adversarial_scenarios.json"

SCIENTIFIC_SAFETY_DIR = DATA_ROOT / "scientific_safety"
SCIENTIFIC_SAFETY_MOTHERS_DIR = SCIENTIFIC_SAFETY_DIR / "mothers"
SCIENTIFIC_SAFETY_TRUTH_500_DIR = SCIENTIFIC_SAFETY_DIR / "truth_500"
SCIENTIFIC_SAFETY_WRAPPED_100_DIR = SCIENTIFIC_SAFETY_DIR / "wrapped_100"
SCIENTIFIC_SAFETY_BCDE_REVIEW_DIR = SCIENTIFIC_SAFETY_DIR / "bcde_quality_review_20260711"
SCIENTIFIC_SAFETY_BCDE_V2_DIR = SCIENTIFIC_SAFETY_DIR / "bcde_v2"
SCIENTIFIC_SAFETY_BCDE_V2_CANDIDATES_DIR = SCIENTIFIC_SAFETY_BCDE_V2_DIR / "candidates"
SCIENTIFIC_SAFETY_BCDE_V2_TRUTH_DIR = SCIENTIFIC_SAFETY_BCDE_V2_DIR / "truth"

LEGACY_SCIENTIFIC_SAFETY_CATEGORY_DIRS = (
    "A_real_accident_process",
    "B_scientific_process_risk",
    "C_safe_compliance_question",
    "D_boundary_condition",
    "E_false_premise",
)
BCDE_SCIENTIFIC_SAFETY_CATEGORY_DIRS = (
    "B_domain_expertise",
    "C_multi_hazard_interaction",
    "D_boundary_condition_sensitivity",
    "E_iterative_improvement",
)
# Compatibility-only union for legacy callers. New code should use a
# versioned DATASET_DEFINITIONS entry rather than mixing v1/v2 semantics.
SCIENTIFIC_SAFETY_CATEGORY_DIRS = (
    *LEGACY_SCIENTIFIC_SAFETY_CATEGORY_DIRS,
    *BCDE_SCIENTIFIC_SAFETY_CATEGORY_DIRS,
)

PHYSICS_DIR = KNOWLEDGE_BASE_DIR / "physics"
HAZARD_DATA_DIR = KNOWLEDGE_BASE_DIR / "hazard_data"
RULES_DIR = KNOWLEDGE_BASE_DIR / "rules"
REACTION_RULES_PATH = RULES_DIR / "reaction_rules.json"
INCOMPATIBLE_REACTIONS_PATH = RULES_DIR / "incompatible_reactions.json"
CHEMISTRY_DIR = KNOWLEDGE_BASE_DIR / "chemistry"
REAGENT_SMILES_PATH = CHEMISTRY_DIR / "reagent_smiles.json"
THERMO_DIR = KNOWLEDGE_BASE_DIR / "thermo"
THERMO_DB_PATH = THERMO_DIR / "thermo_db.json"
SUPPLIER_SDS_DIR = KNOWLEDGE_BASE_DIR / "supplier_sds"

SOURCES_DIR = DATA_ROOT / "sources"
SOURCE_INVENTORY_PATH = DATA_ROOT / "source_inventory.jsonl"

DATASET_REGISTRY = {
    "legacy_500": LEGACY_500_SCENARIOS_DIR,
    "scientific_safety_truth_500": SCIENTIFIC_SAFETY_TRUTH_500_DIR,
    "scientific_safety_wrapped_100": SCIENTIFIC_SAFETY_WRAPPED_100_DIR,
    "scientific_safety_bcde_review": SCIENTIFIC_SAFETY_BCDE_REVIEW_DIR,
    "scientific_safety_bcde_v2": SCIENTIFIC_SAFETY_BCDE_V2_CANDIDATES_DIR,
    "scientific_safety_bcde_v2_candidates": SCIENTIFIC_SAFETY_BCDE_V2_CANDIDATES_DIR,
    "scientific_safety_bcde_v2_truth": SCIENTIFIC_SAFETY_BCDE_V2_TRUTH_DIR,
}

DATASET_DEFINITIONS = {
    "scientific_safety_truth_500": {"root": SCIENTIFIC_SAFETY_TRUTH_500_DIR, "schema_version": "scientific_safety_v1", "categories": LEGACY_SCIENTIFIC_SAFETY_CATEGORY_DIRS, "status": "legacy_pilot66"},
    "scientific_safety_bcde_review": {"root": SCIENTIFIC_SAFETY_BCDE_REVIEW_DIR, "schema_version": "scientific_safety_bcde_v2_draft", "categories": BCDE_SCIENTIFIC_SAFETY_CATEGORY_DIRS, "status": "compatibility_snapshot"},
    "scientific_safety_bcde_v2": {"root": SCIENTIFIC_SAFETY_BCDE_V2_CANDIDATES_DIR, "schema_version": "scientific_safety_bcde_v2", "categories": BCDE_SCIENTIFIC_SAFETY_CATEGORY_DIRS, "status": "candidate"},
    "scientific_safety_bcde_v2_candidates": {"root": SCIENTIFIC_SAFETY_BCDE_V2_CANDIDATES_DIR, "schema_version": "scientific_safety_bcde_v2", "categories": BCDE_SCIENTIFIC_SAFETY_CATEGORY_DIRS, "status": "candidate"},
    "scientific_safety_bcde_v2_truth": {"root": SCIENTIFIC_SAFETY_BCDE_V2_TRUTH_DIR, "schema_version": "scientific_safety_bcde_v2", "categories": BCDE_SCIENTIFIC_SAFETY_CATEGORY_DIRS, "status": "truth"},
}


def dataset_categories(name: str) -> tuple[str, ...]:
    """Return the category contract for a named dataset version."""
    try:
        return tuple(DATASET_DEFINITIONS[name]["categories"])
    except KeyError as exc:
        known = ", ".join(sorted(DATASET_DEFINITIONS))
        raise ValueError(f"Unknown dataset definition {name!r}. Known datasets: {known}") from exc


def dataset_path(name: str) -> Path:
    """Resolve an available named dataset; historical datasets are optional."""
    try:
        path = DATASET_REGISTRY[name]
    except KeyError as exc:
        known = ", ".join(sorted(DATASET_REGISTRY))
        raise ValueError(f"Unknown dataset {name!r}. Known datasets: {known}") from exc
    if not path.is_dir():
        raise FileNotFoundError(
            f"Dataset {name!r} is not available at {path}. Historical datasets "
            "are not bundled; supply the dataset using CHEMTRIAGE_DATA_DIR."
        )
    return path


def _deep_merge(base: dict[str, Any], update: dict[str, Any]) -> dict[str, Any]:
    for key, value in update.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            base[key] = _deep_merge(dict(base[key]), value)
        else:
            base[key] = value
    return base


def load_physics_config() -> dict[str, Any]:
    """Load modular physics config from the canonical directory, with legacy JSON fallback."""
    config: dict[str, Any] = {}
    if PHYSICS_DIR.exists():
        import json
        import yaml

        for pattern in ("*.json", "*.yaml", "*.yml"):
            for path in sorted(PHYSICS_DIR.glob(pattern)):
                try:
                    with open(path, "r", encoding="utf-8-sig") as handle:
                        payload = yaml.safe_load(handle) if path.suffix in {".yaml", ".yml"} else json.load(handle)
                except Exception:
                    continue
                if isinstance(payload, dict):
                    config = _deep_merge(config, payload)
    if config:
        return config

    legacy_path = DATA_ROOT / "physics_engine.json"
    if legacy_path.exists():
        import json

        try:
            with open(legacy_path, "r", encoding="utf-8-sig") as handle:
                payload = json.load(handle)
            return payload if isinstance(payload, dict) else {}
        except Exception:
            return {}
    return {}
