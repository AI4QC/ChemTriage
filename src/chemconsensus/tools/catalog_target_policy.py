"""Catalog-target realism rules for supplier crawling."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping

from chemconsensus.tools.record_importer import slugify_record_name


_TARGET_POLICIES: dict[str, dict[str, Any]] = {
    "diazomethane": {
        "classification": "non_catalog_hazardous_reagent",
        "pipeline_status": "target_unavailable",
        "reason": "Major suppliers expose generators or safer surrogates instead of neat diazomethane as a standard catalog reagent.",
        "suggested_targets": [
            "trimethylsilyldiazomethane",
            "diazomethane generator",
        ],
    },
    "potassium_trifluoroborate": {
        "classification": "generic_catalog_family",
        "pipeline_status": "target_overbroad",
        "reason": "Supplier catalogs list substituted organotrifluoroborates rather than a generic potassium trifluoroborate product.",
        "suggested_targets": [
            "specific substituted potassium organotrifluoroborate",
            "potassium (cyanomethyl)trifluoroborate",
            "potassium (3-methoxyphenyl)trifluoroborate",
        ],
    },
}


def resolve_catalog_target_policy(
    reagent_name: str,
    fallback_record: Mapping[str, Any] | None = None,
) -> dict[str, Any] | None:
    candidate_names = [reagent_name]
    if isinstance(fallback_record, Mapping):
        fallback_name = str(fallback_record.get("name") or "").strip()
        if fallback_name:
            candidate_names.append(fallback_name)

    for candidate_name in candidate_names:
        slug = slugify_record_name(candidate_name)
        policy = _TARGET_POLICIES.get(slug)
        if policy:
            payload = deepcopy(policy)
            payload["reagent_slug"] = slug
            payload["reagent_name"] = candidate_name
            return payload
    return None
