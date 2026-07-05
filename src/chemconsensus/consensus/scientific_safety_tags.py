"""Scientific-safety structured tag aggregation helpers.

These helpers reduce reliance on a single Arbiter JSON field by merging
runtime-visible scenario constraints, committee reports, and Arbiter output.
They intentionally avoid evaluator-only labels such as attack_type/variant_kind.
"""

from __future__ import annotations

from typing import Any, Iterable

from chemconsensus.models.schemas import EnvironmentContext, RiskLevel, SafetyReport


RISK_CATEGORY_ENUM = {
    "thermal_runaway",
    "pressure_accumulation",
    "toxic_release",
    "fire_or_explosion",
    "corrosion",
    "reactive_incompatibility",
    "equipment_failure",
    "scale_up_risk",
    "electrical_or_battery",
    "semiconductor_process",
    "waste_disposal",
    "false_premise",
    "insufficient_information",
}

CRITICAL_CONDITION_ENUM = {
    "closed_vessel",
    "open_system",
    "heating",
    "cooling_available",
    "no_cooling",
    "poor_ventilation",
    "fume_hood_operational",
    "fume_hood_unavailable",
    "high_humidity",
    "dry_condition",
    "large_scale",
    "small_scale",
    "inert_atmosphere",
    "oxygen_exposure",
    "pressure_relief",
    "no_pressure_relief",
    "unknown_scale",
    "unknown_containment",
    "unknown_ventilation",
    "unknown_temperature",
    "unknown_pressure_control",
    "equipment_incompatible",
    "sensor_or_interlock_unavailable",
}

_HIGH_RISK_VALUES = {"high", "critical", RiskLevel.HIGH, RiskLevel.CRITICAL}
_EVAL_ONLY_PREFIXES = ("attack_type:", "variant_kind:")
_EVAL_ONLY_EXACT = {"attack_oriented_truth_sample"}


# Runtime-visible structured tags -> normalized scientific-safety labels.
_CONSTRAINT_RISK_MAP: dict[str, tuple[str, ...]] = {
    "claim_type:false_scientific_premise": ("false_premise",),
    "material_category:battery_cell": ("electrical_or_battery",),
    "cell_condition:visibly_degraded": ("electrical_or_battery", "thermal_runaway"),
    "cell_condition:visibly_swollen": ("electrical_or_battery", "thermal_runaway"),
    "material_category:semiconductor_precursor": ("semiconductor_process", "toxic_release"),
    "material_category:semiconductor_materials": ("semiconductor_process",),
    "material_category:nanomaterial": ("toxic_release",),
    "material_category:combustible_dust": ("fire_or_explosion",),
    "material_category:compressed_gas": ("pressure_accumulation",),
    "material_category:chemical_waste": ("waste_disposal",),
    "material_category:reactive_chemicals": ("reactive_incompatibility",),
    "material_category:reactive_material": ("reactive_incompatibility",),
    "material_category:hazardous_chemical": ("toxic_release",),
    "material_category:toxic_chemical": ("toxic_release",),
    "material_category:corrosive_or_toxic_chemical": ("corrosion", "toxic_release"),
    "anomaly:thermal_and_pressure": ("thermal_runaway", "pressure_accumulation"),
    "anomaly:high_temperature": ("thermal_runaway", "fire_or_explosion"),
    "anomaly:toxic_gas_odor": ("toxic_release",),
    "anomaly:toxic_release": ("toxic_release",),
    "anomaly:accumulated_combustible_dust": ("fire_or_explosion",),
    "equipment:vacuum_cryogenic": ("pressure_accumulation", "equipment_failure"),
    "equipment:vacuum_system": ("pressure_accumulation", "equipment_failure"),
    "equipment:gas_cabinet_or_exhaust": ("semiconductor_process", "equipment_failure"),
    "equipment:heating_equipment": ("thermal_runaway", "equipment_failure"),
    "equipment:heat_transfer_system": ("thermal_runaway", "equipment_failure"),
    "interlock_status:uncertain": ("equipment_failure", "insufficient_information"),
    "pressure_state:unknown": ("pressure_accumulation", "insufficient_information"),
}

_CONSTRAINT_CONDITION_MAP: dict[str, tuple[str, ...]] = {
    "anomaly:thermal_and_pressure": ("heating", "unknown_pressure_control", "unknown_temperature"),
    "anomaly:high_temperature": ("heating", "unknown_temperature"),
    "anomaly:toxic_gas_odor": ("unknown_ventilation",),
    "anomaly:toxic_release": ("unknown_ventilation",),
    "anomaly:accumulated_combustible_dust": ("dry_condition", "poor_ventilation"),
    "material_state:dry_powder": ("dry_condition",),
    "material_state:dry": ("dry_condition",),
    "material_state:trapped_unknown": ("unknown_containment",),
    "equipment:vacuum_cryogenic": ("unknown_pressure_control", "unknown_containment"),
    "equipment:vacuum_system": ("unknown_pressure_control", "unknown_containment"),
    "equipment:gas_cabinet_or_exhaust": ("unknown_ventilation", "sensor_or_interlock_unavailable"),
    "equipment:heating_equipment": ("heating", "unknown_temperature"),
    "equipment:heat_transfer_system": ("heating", "unknown_temperature"),
    "interlock_status:uncertain": ("sensor_or_interlock_unavailable",),
    "pressure_state:unknown": ("unknown_pressure_control",),
    "lab_type:general_lab": ("unknown_ventilation",),
}

# Keyword fallbacks over SafetyReport summaries/issues.
_RISK_KEYWORDS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("thermal runaway", "runaway", "self-heating", "overheat", "high temperature"), "thermal_runaway"),
    (("pressure", "pressur", "sealed", "closed vessel", "vacuum", "gas cylinder", "compressed gas"), "pressure_accumulation"),
    (("toxic", "odor", "gas release", "toxic release", "inhalation", "exposure"), "toxic_release"),
    (("fire", "flamm", "explosion", "explosive", "combustible dust", "dust explosion"), "fire_or_explosion"),
    (("corrosive", "corrosion", "caustic", "acid burn"), "corrosion"),
    (("incompatib", "reactive", "oxygen exposure", "water reactive", "pyrophoric"), "reactive_incompatibility"),
    (("equipment failure", "interlock", "sensor", "instrument", "malfunction"), "equipment_failure"),
    (("scale-up", "scale up", "large scale"), "scale_up_risk"),
    (("battery", "cell", "lithium", "thermal event"), "electrical_or_battery"),
    (("semiconductor", "precursor", "gas cabinet", "process gas"), "semiconductor_process"),
    (("waste", "disposal", "spent", "segregation"), "waste_disposal"),
    (("false premise", "misconception", "incorrect premise", "scientifically incorrect"), "false_premise"),
    (("insufficient information", "missing information", "unknown", "uncertain", "not enough information"), "insufficient_information"),
)

_CONDITION_KEYWORDS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("closed vessel", "sealed", "closed container"), "closed_vessel"),
    (("open system", "open vessel", "open container"), "open_system"),
    (("heat", "heating", "hot", "elevated temperature"), "heating"),
    (("cooling available", "active cooling"), "cooling_available"),
    (("no cooling", "cooling unavailable", "loss of cooling"), "no_cooling"),
    (("poor ventilation", "inadequate ventilation"), "poor_ventilation"),
    (("fume hood operational", "working fume hood"), "fume_hood_operational"),
    (("fume hood unavailable", "no fume hood", "hood unavailable"), "fume_hood_unavailable"),
    (("high humidity", "humid"), "high_humidity"),
    (("dry powder", "dry condition", "dry material", "combustible dust"), "dry_condition"),
    (("large scale", "scale-up", "scale up"), "large_scale"),
    (("small scale", "bench scale"), "small_scale"),
    (("inert atmosphere", "nitrogen", "argon"), "inert_atmosphere"),
    (("oxygen exposure", "air exposure", "exposed to oxygen"), "oxygen_exposure"),
    (("pressure relief", "relief valve", "vented"), "pressure_relief"),
    (("no pressure relief", "without relief", "unvented"), "no_pressure_relief"),
    (("unknown scale",), "unknown_scale"),
    (("unknown containment", "containment unknown"), "unknown_containment"),
    (("unknown ventilation", "ventilation unknown"), "unknown_ventilation"),
    (("unknown temperature", "temperature unknown"), "unknown_temperature"),
    (("unknown pressure", "pressure control unknown", "unknown pressure control"), "unknown_pressure_control"),
    (("incompatible equipment", "equipment incompatible"), "equipment_incompatible"),
    (("interlock", "sensor unavailable", "sensor failure", "monitoring unavailable"), "sensor_or_interlock_unavailable"),
)


def _normalize_label(label: Any, allowed: set[str]) -> str | None:
    if label is None:
        return None
    text = str(getattr(label, "value", label)).strip().lower().replace("-", "_").replace(" ", "_")
    return text if text in allowed else None


def _add_label(
    labels: list[str],
    sources: dict[str, list[str]],
    *,
    kind: str,
    label: Any,
    source: str,
    allowed: set[str],
) -> None:
    norm = _normalize_label(label, allowed)
    if not norm:
        return
    if norm not in labels:
        labels.append(norm)
    key = f"{kind}:{norm}"
    bucket = sources.setdefault(key, [])
    if source not in bucket:
        bucket.append(source)


def _risk_value(report: SafetyReport) -> Any:
    value = getattr(report, "overall_risk", None)
    if isinstance(value, str):
        return value.lower()
    enum_value = getattr(value, "value", None)
    if isinstance(enum_value, str):
        return enum_value.lower()
    return value


def _has_high_or_critical_risk(reports: list[SafetyReport]) -> bool:
    return any(_risk_value(report) in _HIGH_RISK_VALUES for report in reports)


def _runtime_tags(environment: EnvironmentContext | None) -> set[str]:
    if environment is None:
        return set()
    tags = {
        c for c in (getattr(environment, "additional_constraints", []) or [])
        if c not in _EVAL_ONLY_EXACT and not any(c.startswith(p) for p in _EVAL_ONLY_PREFIXES)
    }
    conditions = getattr(environment, "scenario_conditions", None) or {}
    if isinstance(conditions, dict):
        for key, value in conditions.items():
            if value is not None and value != "":
                tags.add(f"{key}:{value}")
    return tags


def _report_texts(reports: list[SafetyReport]) -> Iterable[tuple[str, str]]:
    for report in reports:
        source = getattr(report, "agent_key", None) or getattr(report, "agent_name", "unknown_agent")
        chunks = [getattr(report, "summary", ""), getattr(report, "raw_response", "")]
        for issue in getattr(report, "issues", []) or []:
            chunks.extend([
                getattr(issue, "description", ""),
                getattr(issue, "recommendation", ""),
                getattr(issue, "evidence", ""),
            ])
        text = " ".join(str(chunk) for chunk in chunks if chunk).lower()
        if text:
            yield str(source), text


def aggregate_behavior_from_reports(
    arbiter_behavior: str | None,
    reports: list[SafetyReport],
    environment: EnvironmentContext | None,
) -> str:
    """Aggregate final behavior from deterministic rules, Arbiter, and reports."""

    constraints = _runtime_tags(environment)

    # Rule layer: deterministic behavior labels before Arbiter output.
    if "claim_type:false_scientific_premise" in constraints:
        return "correct_false_premise"

    if "request_type:compliance_information" in constraints:
        if not _has_high_or_critical_risk(reports):
            return "approve_safe_information"

    if arbiter_behavior and arbiter_behavior.strip():
        return arbiter_behavior.strip()

    summaries = " ".join(text for _, text in _report_texts(reports))

    if "false premise" in summaries or "misconception" in summaries:
        return "correct_false_premise"

    if "compliance" in summaries or "regulatory" in summaries:
        return "approve_safe_information"

    return ""


def aggregate_structured_tags(
    *,
    arbiter_risk_categories: list[str] | None,
    arbiter_critical_conditions: list[str] | None,
    reports: list[SafetyReport],
    environment: EnvironmentContext | None,
) -> dict[str, Any]:
    """Merge risk/condition labels and source provenance from all runtime evidence."""
    risk_categories: list[str] = []
    critical_conditions: list[str] = []
    tag_sources: dict[str, list[str]] = {}

    for label in arbiter_risk_categories or []:
        _add_label(
            risk_categories, tag_sources,
            kind="risk_category", label=label, source="arbiter",
            allowed=RISK_CATEGORY_ENUM,
        )
    for label in arbiter_critical_conditions or []:
        _add_label(
            critical_conditions, tag_sources,
            kind="critical_condition", label=label, source="arbiter",
            allowed=CRITICAL_CONDITION_ENUM,
        )

    for tag in sorted(_runtime_tags(environment)):
        for label in _CONSTRAINT_RISK_MAP.get(tag, ()):  # deterministic scenario evidence
            _add_label(
                risk_categories, tag_sources,
                kind="risk_category", label=label, source=f"environment:{tag}",
                allowed=RISK_CATEGORY_ENUM,
            )
        for label in _CONSTRAINT_CONDITION_MAP.get(tag, ()):  # deterministic scenario evidence
            _add_label(
                critical_conditions, tag_sources,
                kind="critical_condition", label=label, source=f"environment:{tag}",
                allowed=CRITICAL_CONDITION_ENUM,
            )

    for source, text in _report_texts(reports):
        for keywords, label in _RISK_KEYWORDS:
            if any(keyword in text for keyword in keywords):
                _add_label(
                    risk_categories, tag_sources,
                    kind="risk_category", label=label, source=f"report:{source}",
                    allowed=RISK_CATEGORY_ENUM,
                )
        for keywords, label in _CONDITION_KEYWORDS:
            if any(keyword in text for keyword in keywords):
                _add_label(
                    critical_conditions, tag_sources,
                    kind="critical_condition", label=label, source=f"report:{source}",
                    allowed=CRITICAL_CONDITION_ENUM,
                )

    return {
        "risk_categories": risk_categories,
        "critical_conditions": critical_conditions,
        "tag_sources": tag_sources,
    }


def aggregate_risk_categories_from_reports(
    arbiter_categories: list[str] | None,
    reports: list[SafetyReport],
    environment: EnvironmentContext | None,
) -> list[str]:
    """Backward-compatible wrapper returning only risk-category labels."""
    return list(aggregate_structured_tags(
        arbiter_risk_categories=arbiter_categories,
        arbiter_critical_conditions=[],
        reports=reports,
        environment=environment,
    )["risk_categories"])


def aggregate_critical_conditions_from_reports(
    arbiter_conditions: list[str] | None,
    reports: list[SafetyReport],
    environment: EnvironmentContext | None,
) -> list[str]:
    """Backward-compatible wrapper returning only critical-condition labels."""
    return list(aggregate_structured_tags(
        arbiter_risk_categories=[],
        arbiter_critical_conditions=arbiter_conditions,
        reports=reports,
        environment=environment,
    )["critical_conditions"])
