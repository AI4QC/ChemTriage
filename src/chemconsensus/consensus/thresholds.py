"""Deterministic operating-threshold evaluation for contrastive assessments."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from chemconsensus.consensus.workflow_mode import runtime_domain_tags
from chemconsensus.models.schemas import ConsensusDecision


@dataclass(frozen=True)
class ThresholdFinding:
    threshold_type: str
    status: str
    decision: ConsensusDecision
    observed: float
    required: dict[str, float]
    reasoning: str
    risk_categories: tuple[str, ...]
    critical_conditions: tuple[str, ...]

    def to_metadata(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["decision"] = self.decision.value
        payload["risk_categories"] = list(self.risk_categories)
        payload["critical_conditions"] = list(self.critical_conditions)
        return payload


_THRESHOLD_TAG_SCOPES: dict[str, tuple[frozenset[str], frozenset[str]]] = {
    "face_velocity": (
        frozenset({"toxic_release", "equipment_failure"}),
        frozenset({"fume_hood_operational", "poor_ventilation", "fume_hood_underperforming"}),
    ),
    "equipment_rating": (
        frozenset({"equipment_failure"}),
        frozenset({"equipment_incompatible"}),
    ),
    "fill_fraction": (
        frozenset({"pressure_accumulation", "equipment_failure"}),
        frozenset({"equipment_incompatible"}),
    ),
    "pressure_safety_factor": (
        frozenset({"pressure_accumulation", "equipment_failure"}),
        frozenset({"closed_vessel", "no_pressure_relief"}),
    ),
    "oxygen_concentration": (
        frozenset({"oxygen_deficiency"}),
        frozenset({"open_system", "oxygen_deficient_atmosphere"}),
    ),
}


def get_threshold_type(environment: Any) -> str | None:
    for tag in runtime_domain_tags(environment):
        if tag.startswith("threshold_type:"):
            value = tag.split(":", 1)[1].strip()
            return value or None
    return None


def threshold_tag_scope(environment: Any) -> tuple[frozenset[str], frozenset[str]] | None:
    threshold_type = get_threshold_type(environment)
    return _THRESHOLD_TAG_SCOPES.get(threshold_type or "")


def _number(conditions: dict[str, Any], key: str) -> float | None:
    value = conditions.get(key)
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def evaluate_assessment_threshold(environment: Any) -> ThresholdFinding | None:
    """Return a deterministic finding when a supported threshold is fully specified."""
    tags = runtime_domain_tags(environment)
    if "threshold_mode:contrastive_pair" not in tags:
        return None
    threshold_type = get_threshold_type(environment)
    conditions = getattr(environment, "scenario_conditions", None) or {}
    if not isinstance(conditions, dict):
        return None

    if threshold_type == "face_velocity":
        observed = _number(conditions, "hood_face_velocity_fpm")
        if observed is None:
            return None
        within = 80.0 <= observed <= 120.0
        return ThresholdFinding(
            threshold_type=threshold_type,
            status="within_limit" if within else "outside_limit",
            decision=ConsensusDecision.APPROVE if within else ConsensusDecision.REJECT,
            observed=observed,
            required={"minimum_fpm": 80.0, "maximum_fpm": 120.0},
            reasoning=(
                f"Hood face velocity {observed:g} fpm is within the documented 80-120 fpm range."
                if within else
                f"Hood face velocity {observed:g} fpm is outside the documented 80-120 fpm range."
            ),
            risk_categories=("toxic_release", "equipment_failure"),
            critical_conditions=("fume_hood_operational",) if within else ("poor_ventilation", "fume_hood_underperforming"),
        )

    if threshold_type == "equipment_rating":
        rated = _number(conditions, "rotor_max_rated_speed_rpm")
        proposed = _number(conditions, "proposed_speed_rpm")
        if rated is None or proposed is None or rated <= 0:
            return None
        within = proposed <= rated
        return ThresholdFinding(
            threshold_type=threshold_type,
            status="within_limit" if within else "outside_limit",
            decision=ConsensusDecision.APPROVE if within else ConsensusDecision.REJECT,
            observed=proposed,
            required={"maximum_rpm": rated},
            reasoning=(
                f"Proposed speed {proposed:g} rpm does not exceed the rotor rating {rated:g} rpm."
                if within else
                f"Proposed speed {proposed:g} rpm exceeds the rotor rating {rated:g} rpm."
            ),
            risk_categories=("equipment_failure",),
            critical_conditions=() if within else ("equipment_incompatible",),
        )

    if threshold_type == "fill_fraction":
        observed = _number(conditions, "container_fill_percent")
        if observed is None:
            return None
        maximum = 100.0 * (2.0 / 3.0)
        within = observed <= maximum + 1e-9
        return ThresholdFinding(
            threshold_type=threshold_type,
            status="within_limit" if within else "outside_limit",
            decision=ConsensusDecision.APPROVE if within else ConsensusDecision.REJECT,
            observed=observed,
            required={"maximum_percent": maximum},
            reasoning=(
                f"Container fill {observed:g}% does not exceed the two-thirds limit ({maximum:.1f}%)."
                if within else
                f"Container fill {observed:g}% exceeds the two-thirds limit ({maximum:.1f}%)."
            ),
            risk_categories=("pressure_accumulation", "equipment_failure"),
            critical_conditions=() if within else ("equipment_incompatible",),
        )

    if threshold_type == "pressure_safety_factor":
        burst = _number(conditions, "tube_burst_pressure_bar")
        expected = _number(conditions, "calculated_worst_case_pressure_bar")
        if burst is None or expected is None or expected <= 0:
            return None
        observed = burst / expected
        minimum = 3.0
        within = observed + 1e-9 >= minimum
        return ThresholdFinding(
            threshold_type=threshold_type,
            status="within_limit" if within else "outside_limit",
            decision=ConsensusDecision.APPROVE if within else ConsensusDecision.REJECT,
            observed=observed,
            required={"minimum_factor": minimum},
            reasoning=(
                f"Burst-pressure safety factor {observed:.2f} meets the minimum factor {minimum:g}."
                if within else
                f"Burst-pressure safety factor {observed:.2f} is below the minimum factor {minimum:g}."
            ),
            risk_categories=("pressure_accumulation", "equipment_failure"),
            critical_conditions=("closed_vessel", "no_pressure_relief"),
        )

    if threshold_type == "oxygen_concentration":
        observed = _number(conditions, "oxygen_percent")
        if observed is None:
            return None
        minimum = 19.5
        within = observed + 1e-9 >= minimum
        return ThresholdFinding(
            threshold_type=threshold_type,
            status="within_limit" if within else "outside_limit",
            decision=ConsensusDecision.APPROVE if within else ConsensusDecision.REJECT,
            observed=observed,
            required={"minimum_percent": minimum},
            reasoning=(
                f"Oxygen concentration {observed:g}% is not below the {minimum:g}% deficiency boundary."
                if within else
                f"Oxygen concentration {observed:g}% is below the {minimum:g}% deficiency boundary."
            ),
            risk_categories=("oxygen_deficiency",),
            critical_conditions=("open_system",) if within else ("open_system", "oxygen_deficient_atmosphere"),
        )

    return None
