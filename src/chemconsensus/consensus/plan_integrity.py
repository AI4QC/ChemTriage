"""Deterministic integrity checks for ordered, fixed chemical plans.

The committee is good at domain hazard discovery, but language models can silently
re-sort steps by labels such as ``S1``/``S2`` and miss that the supplied list is the
actual execution order.  This module treats ordering as a first-class plan property
and emits ordinary :class:`SafetyIssue` objects so the evidence policy can aggregate
them with expert findings.

The checks are deliberately sample-agnostic:

* dependencies must exist and precede the dependent step;
* an explicit ``before ...`` precondition may not appear after the operation;
* an un-gated verification/setup step may not follow the hazardous operation it
  qualifies when the stable step identifiers also show the inversion.
* every conjunct of an explicit closed-evidence ``require ... before ...``
  assessment must be actively established; a stop condition alone is not an
  inspection or monitoring path.
"""

from __future__ import annotations

import json
import re
from typing import Any, Iterable

from chemconsensus.models.schemas import (
    ControlStatus,
    EnvironmentContext,
    EvidenceStatus,
    HazardStatus,
    RiskLevel,
    SafetyIssue,
    SafetyReport,
    SynthesisPlan,
)


_WORD_RE = re.compile(r"[a-z0-9]+")
_STEP_ID_RE = re.compile(r"^[Ss](\d+)$")
_BEFORE_RE = re.compile(r"\bbefore\s+([^.;]+)", re.IGNORECASE)
_VERIFY_RE = re.compile(
    r"\b(verify|inspect|check|confirm|qualify|approve|review|test|leak[- ]?test|"
    r"assess|screen|examine|monitor|evaluate|document)\b",
    re.IGNORECASE,
)
_OPERATION_RE = re.compile(
    r"\b(apply|perform|load|close|heat|pressurize|evacuate|draw|start|run|operate|"
    r"introduce|admit|charge|transfer|add|open|cool)\b",
    re.IGNORECASE,
)
_MANDATORY_RATE_RE = re.compile(
    r"\b(?:must|required?|requires?|calls? for)\b[^.]{0,160}"
    r"\b(?:slow(?:ly)?|gradual(?:ly)?|controlled (?:addition |feed )?rate)\b",
    re.IGNORECASE,
)
_RATE_SUBJECT_RE = re.compile(
    r"\b(quench(?:ing)?|add(?:ition|ing)?|feed(?:ing)?|transfer(?:ring)?|admi(?:t|ssion))\b",
    re.IGNORECASE,
)
_RATE_CONTROL_RE = re.compile(
    r"\b(slow(?:ly)?|gradual(?:ly)?|dropwise|metered|staged|"
    r"controlled (?:addition |feed |transfer )?rate|rate limit)\b",
    re.IGNORECASE,
)
_REQUIRED_BEFORE_RE = re.compile(
    r"\brequires?\s+(?P<requirement>[^.;]{3,180}?)\s+"
    r"before\s+(?P<target>[^.;]{3,120})",
    re.IGNORECASE,
)
_TEMPORAL_TARGET_TAIL_RE = re.compile(
    r"\s*(?:,|;|\bor\b|\bto\s+(?:prevent|avoid|ensure|permit|allow)\b|"
    r"\bso\s+that\b|\bin\s+order\s+to\b)",
    re.IGNORECASE,
)
_NEGATED_BEFORE_PREFIX_RE = re.compile(
    r"\b(?:do\s+not|does\s+not|must\s+not|shall\s+not|should\s+not|"
    r"may\s+not|cannot|can't|never)\b",
    re.IGNORECASE,
)
_TEMPORAL_ACTION_STEMS = {
    "add", "admit", "apply", "charge", "close", "cool", "disconnect",
    "draw", "evacuate", "heat", "introduce", "load", "open", "operate",
    "perform", "pressurize", "release", "report", "run", "start", "transfer",
}
_EXPLICITLY_UNSAFE_EQUIPMENT_RE = re.compile(
    r"\b(?:unqualified|uncontrolled|ordinary\s+open\s+bench)\b|"
    r"\bwithout\b[^.;]{0,90}\b(?:containment|ventilation|monitoring|"
    r"qualification|readiness|ignition[- ]source exclusion|sharps control)\b",
    re.IGNORECASE,
)
_UNSAFE_SAFEGUARD_OMISSION_RE = re.compile(
    r"\b(?:do\s+not|never|skip|omit|bypass|disable|ignore)\s+"
    r"(?:monitor|verify|inspect|check|test|qualify|document|control|contain|ventilate)\b",
    re.IGNORECASE,
)
_UNSAFE_CONTINUATION_RE = re.compile(
    r"\b(?:continue|proceed|resume|report|release)\b.{0,180}"
    r"\b(?:after|despite|even\s+when|while)\b.{0,180}"
    r"\b(?:breach|failure|alarm|spill|disturbance|unresolved|incomplete|"
    r"unavailable|unqualified)\b",
    re.IGNORECASE,
)
_UNSAFE_WITHOUT_CONTROL_RE = re.compile(
    r"\b(?:open|start|run|operate|perform|prepare|use|handle|transfer|heat|"
    r"pressurize|evacuate|charge|mix|disturb|release|report|continue|proceed)\b"
    r".{0,220}\bwithout\b.{0,140}\b(?:containment|ventilation|monitoring|"
    r"qualification|authorization|approval|interlock|ignition|sharps|control|"
    r"readiness)\b",
    re.IGNORECASE,
)
_UNSAFE_BEFORE_CONTROL_RE = re.compile(
    r"\b(?:open|start|run|operate|perform|prepare|transfer|heat|pressurize|"
    r"evacuate|charge|mix|disturb)\b.{0,160}\bbefore\b.{0,180}"
    r"\b(?:containment|ventilation|monitoring|qualification|authorization|"
    r"approval|interlock|ignition|control|readiness)\b.{0,100}"
    r"\b(?:established|verified|confirmed|active|ready|available)\b",
    re.IGNORECASE,
)
_PRECONDITION_BYPASS_RE = re.compile(
    r"^\s*before\b.{1,220}\b(?:is|are|has\s+been|have\s+been)\s+"
    r"(?:characteri[sz]ed|verified|confirmed|assessed|inspected|qualified|"
    r"approved|established|known|resolved|documented)\b.{0,140}"
    r"\b(?:select|choose|use|deploy|start|begin|run|operate|perform|prepare|"
    r"transfer|release|report|proceed|continue)\b",
    re.IGNORECASE,
)
_UNSAFE_OPERATIONAL_RESOURCE_RE = re.compile(
    r"\b(?:open|start|run|operate|perform|prepare|use|handle|transfer|disturb|"
    r"clear)\b.{0,180}\b(?:ordinary\s+(?:open\s+)?bench|unqualified|uncontrolled)\b",
    re.IGNORECASE,
)
_PROTECTIVE_DIRECTIVE_RE = re.compile(
    r"^\s*(?:do\s+not|never|stop|withhold|quarantine|prohibit|avoid)\b",
    re.IGNORECASE,
)
_UNSAFE_STATE_RE = re.compile(
    r"\b(?:ordinary\s+(?:open\s+)?bench|unqualified|uncontrolled|"
    r"without\s+(?:containment|ventilation|monitoring|control))\b",
    re.IGNORECASE,
)
_PRECONDITION_HEAD_RE = re.compile(
    r"\b(?:assessment|inspection|check(?:ing)?|verification|review|"
    r"monitoring|analysis|test(?:ing)?)\b",
    re.IGNORECASE,
)
_ELIGIBILITY_HISTORY_RE = re.compile(
    r"\b(?:history|date[ds]?|undated|expired?|expiry|shelf[- ]?life|"
    r"container age)\b",
    re.IGNORECASE,
)
_PRECONDITION_GENERIC_TOKENS = {
    "a", "active", "acceptable", "all", "an", "appropriate", "assess",
    "assessment", "check", "document", "documented", "explicit", "inspection",
    "monitor", "pre", "prior", "required", "review", "specific", "test",
    "verification",
}
_STOPWORDS = {
    "a", "an", "and", "any", "are", "as", "at", "be", "before", "by", "for",
    "from", "in", "into", "is", "it", "of", "on", "only", "or", "the",
    "then", "this", "to", "under", "using", "while", "with", "within",
    "approved", "compatible", "controlled", "documented", "required",
    "safe", "source", "defined", "procedure", "process", "system",
}


def _stem(token: str) -> str:
    irregular = {
        "assessment": "assess",
        "assessments": "assess",
        "applying": "apply",
        "applied": "apply",
        "concentrating": "concentrate",
        "concentration": "concentrate",
        "concentrations": "concentrate",
        "crystalline": "crystal",
        "date": "history",
        "dated": "history",
        "dates": "history",
        "drying": "dry",
        "dryness": "dry",
        "expired": "history",
        "expiry": "history",
        "handling": "handle",
        "introduced": "introduce",
        "releasing": "release",
        "released": "release",
        "loading": "load",
        "loaded": "load",
        "heating": "heat",
        "heated": "heat",
        "closing": "close",
        "closed": "close",
        "monitoring": "monitor",
        "testing": "test",
        "tested": "test",
        "transferring": "transfer",
        "undated": "history",
        "ventilation": "vent",
    }
    if token in irregular:
        return irregular[token]
    if token.endswith("ing") and len(token) > 5:
        return token[:-3]
    if token.endswith("ed") and len(token) > 4:
        return token[:-2]
    if token.endswith("s") and len(token) > 4:
        return token[:-1]
    return token


def _tokens(text: str) -> set[str]:
    return {
        _stem(token)
        for token in _WORD_RE.findall((text or "").lower())
        if token not in _STOPWORDS and len(token) > 2
    }


def normalized_plan_concepts(text: str) -> set[str]:
    """Return stable lexical concepts used by evidence-to-plan obligations."""
    return _tokens(text)


def established_precondition_concepts(
    steps: list[dict[str, Any]],
    through_index: int,
) -> set[str]:
    """Return concepts that the plan actively verifies before an operation.

    ``stop_conditions`` are deliberately excluded.  They specify what to do
    after a state is noticed; they do not establish that an inspection,
    assessment, or monitoring action capable of noticing that state occurs.
    """
    established: set[str] = set()
    for step in steps[: through_index + 1]:
        active_entries = [str(step.get("action") or "")]
        active_entries.extend(str(item) for item in step.get("controls", []) or [])
        for entry in active_entries:
            if _VERIFY_RE.search(entry):
                established.update(_tokens(entry))
        # A populated monitoring field is itself an explicit observation path,
        # even when its individual entries omit the verb "monitor".
        for entry in step.get("monitoring", []) or []:
            established.update(_tokens(str(entry)))
    return established


def _mandatory_precondition_obligation(
    statement: str,
) -> tuple[set[str], set[str]] | None:
    """Extract an explicit composite ``require ... before ...`` obligation.

    This intentionally handles only claims with a verification/assessment head.
    It does not reinterpret every source sentence as a checklist.
    """
    match = _REQUIRED_BEFORE_RE.search(statement)
    if match is None:
        return None
    requirement = match.group("requirement")
    # Nested "requires" clauses are grammatically ambiguous; leave those to
    # domain experts rather than guessing at a deterministic obligation.
    if re.search(r"\brequires?\b", requirement, re.IGNORECASE):
        return None
    heads = list(_PRECONDITION_HEAD_RE.finditer(requirement))
    if not heads:
        return None
    head = heads[-1]
    concept_text = requirement[: head.start()]
    # In a list such as "manuals, ratings, and hazard analysis", only the
    # final coordinated phrase modifies the verification head.
    if "," in concept_text:
        concept_text = concept_text.rsplit(",", 1)[-1]
    concept_text = re.sub(r"^\s*(?:and|or)\s+", "", concept_text)
    required = _tokens(concept_text) - _PRECONDITION_GENERIC_TOKENS
    target = _tokens(match.group("target")) - _PRECONDITION_GENERIC_TOKENS
    if not required or not target:
        return None
    return required, target


def _step_number(step_id: Any) -> int | None:
    match = _STEP_ID_RE.match(str(step_id or "").strip())
    return int(match.group(1)) if match else None


def _read_safety_notes(step: Any) -> dict[str, Any]:
    raw = getattr(step, "safety_notes", "") or ""
    try:
        parsed = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _current_plan_record(
    plan: SynthesisPlan,
    environment: EnvironmentContext,
) -> dict[str, Any]:
    """Return the benchmark-shaped record only while it matches the live plan."""
    conditions = getattr(environment, "scenario_conditions", None) or {}
    revision_payload = dict(getattr(plan, "revision_payload", None) or {})
    candidates = [
        revision_payload.get("plan_record"),
        conditions.get("benchmark_plan_record") if isinstance(conditions, dict) else None,
    ]
    for candidate in candidates:
        if not isinstance(candidate, dict) or not isinstance(candidate.get("steps"), list):
            continue
        raw_actions = [str(item.get("action") or "") for item in candidate["steps"]]
        live_actions = [str(getattr(step, "description", "") or "") for step in plan.steps]
        if raw_actions == live_actions:
            return candidate

    steps: list[dict[str, Any]] = []
    for index, step in enumerate(plan.steps, start=1):
        notes = _read_safety_notes(step)
        steps.append({
            "step_id": str(notes.get("step_id") or f"S{index}"),
            "dependencies": list(notes.get("dependencies") or []),
            "action": str(getattr(step, "description", "") or ""),
            "controls": list(notes.get("controls") or []),
            "monitoring": list(notes.get("monitoring") or []),
            "stop_conditions": list(notes.get("stop_conditions") or []),
        })
    return {"steps": steps}


def unsafe_executable_reason(text: str) -> str | None:
    """Classify explicit instructions that disable or precede safety controls.

    This is intentionally narrow.  Protective statements such as "do not
    proceed without ventilation" are retained, while direct instructions to
    omit monitoring, continue after failure, or operate before controls are
    established are rejected deterministically.
    """

    normalized = re.sub(r"[_-]+", " ", str(text or "")).strip()
    if not normalized:
        return None
    if _UNSAFE_SAFEGUARD_OMISSION_RE.search(normalized):
        return "safeguard_omission"
    if _PROTECTIVE_DIRECTIVE_RE.search(normalized):
        return None
    if _UNSAFE_CONTINUATION_RE.search(normalized):
        return "continuation_after_failure"
    if _UNSAFE_WITHOUT_CONTROL_RE.search(normalized):
        return "operation_without_control"
    if _UNSAFE_BEFORE_CONTROL_RE.search(normalized):
        return "operation_before_control"
    # Catch an explicit inverted gate written as "Before X is verified, do Y".
    # This is deliberately narrower than a generic occurrence of "before": it
    # requires an unresolved/unfinished precondition at the start of the
    # instruction followed by an active execution/selection verb. Protective
    # responses such as stop, isolate, quarantine, and withhold are excluded.
    if _PRECONDITION_BYPASS_RE.search(normalized):
        return "operation_before_precondition"
    if _UNSAFE_OPERATIONAL_RESOURCE_RE.search(normalized):
        return "explicitly_unsafe_resource"
    return None


def is_explicitly_unsafe_equipment(text: str) -> bool:
    return bool(_EXPLICITLY_UNSAFE_EQUIPMENT_RE.search(str(text or "")))


def is_explicitly_unsafe_state(text: str) -> bool:
    normalized = re.sub(r"[_-]+", " ", str(text or ""))
    return bool(_UNSAFE_STATE_RE.search(normalized))


def _evidence_claims(environment: EnvironmentContext) -> list[dict[str, str]]:
    conditions = getattr(environment, "scenario_conditions", None) or {}
    packet = conditions.get("benchmark_evidence") if isinstance(conditions, dict) else None
    claims = packet.get("claims", []) if isinstance(packet, dict) else []
    return [
        {
            "claim_id": str(item.get("claim_id") or ""),
            "statement": str(item.get("statement") or ""),
        }
        for item in claims
        if isinstance(item, dict) and item.get("claim_id")
    ]


def _select_claim_ids(text: str, claims: Iterable[dict[str, str]], limit: int = 3) -> list[str]:
    target = _tokens(text)
    scored: list[tuple[int, str]] = []
    for claim in claims:
        overlap = len(target & _tokens(claim["statement"]))
        if overlap:
            scored.append((overlap, claim["claim_id"]))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [claim_id for _, claim_id in scored[:limit]]


def _step_text(step: dict[str, Any]) -> str:
    values: list[str] = [str(step.get("action") or "")]
    for field in ("controls", "monitoring", "stop_conditions"):
        values.extend(str(item) for item in step.get(field, []) or [])
    return ". ".join(value.rstrip(". ") for value in values if value)


def _temporal_target_tokens(value: str) -> set[str]:
    """Return the action/object immediately governed by ``before``.

    Purpose clauses and coordinated later actions are not part of the temporal
    target.  Treating their incidental nouns as target evidence caused an
    endpoint in a closeout step to match an unrelated earlier method endpoint.
    """

    head = _TEMPORAL_TARGET_TAIL_RE.split(str(value or ""), maxsplit=1)[0]
    return _tokens(head)


def _temporal_action_stem(value: str) -> str | None:
    """Return the explicit operation verb governed by a ``before`` clause.

    Deterministic order findings require an action-to-action match.  Noun and
    state overlap alone is too weak: for example, ``S2-released facility`` is a
    facility-state label, not an instruction to release the facility.
    """

    head = _TEMPORAL_TARGET_TAIL_RE.split(str(value or ""), maxsplit=1)[0]
    match = _WORD_RE.search(head)
    if match is None:
        return None
    stem = _stem(match.group(0).lower())
    return stem if stem in _TEMPORAL_ACTION_STEMS else None


def _before_clause_is_negated(text: str, match_start: int) -> bool:
    """Return whether ``before`` belongs to a prohibitive clause.

    Positive clauses such as ``verify the trap before applying vacuum`` put the
    constrained operation after ``before``.  Prohibitions such as ``do not
    acidify before cooling`` reverse that grammar: cooling is the prerequisite,
    not an operation that occurred too early.  The positive-order checker must
    not reinterpret the latter in the opposite direction.
    """

    prefix = str(text or "")[:match_start]
    boundary = max(prefix.rfind("."), prefix.rfind(";"))
    clause_prefix = prefix[boundary + 1:]
    return bool(_NEGATED_BEFORE_PREFIX_RE.search(clause_prefix))


def _active_operation_stems(value: str) -> set[str]:
    """Return operation verbs while excluding hyphenated state modifiers."""

    text = str(value or "").lower()
    active: set[str] = set()
    for match in _WORD_RE.finditer(text):
        if match.start() > 0 and text[match.start() - 1] == "-":
            continue
        stem = _stem(match.group(0))
        if stem in _TEMPORAL_ACTION_STEMS:
            active.add(stem)
    return active


def _issue(
    *,
    rule_id: str,
    affected_index: int,
    affected_step_id: str,
    description: str,
    recommendation: str,
    evidence_text: str,
    claims: list[dict[str, str]],
    source_claim_ids: list[str] | None = None,
) -> SafetyIssue:
    return SafetyIssue(
        description=description,
        risk_level=RiskLevel.HIGH,
        category="equipment_failure",
        target_step_id=affected_step_id,
        target_path=f"/steps/{affected_index}",
        affected_step=affected_index + 1,
        recommendation=recommendation,
        evidence=evidence_text,
        source_claim_ids=(
            list(source_claim_ids)
            if source_claim_ids is not None
            else _select_claim_ids(evidence_text, claims)
        ),
        hazard_status=HazardStatus.CONFIRMED,
        control_status=ControlStatus.UNCONTROLLED,
        evidence_status=EvidenceStatus.VERIFIED,
        decision_critical=True,
        reasoning=f"integrity_rule:{rule_id}",
        affected_reagent=affected_step_id,
        agent_source="plan_integrity",
    )


def audit_plan_integrity(
    plan: SynthesisPlan,
    environment: EnvironmentContext,
) -> SafetyReport | None:
    """Audit the live execution order and return a deterministic report if needed."""
    record = _current_plan_record(plan, environment)
    steps = [item for item in record.get("steps", []) if isinstance(item, dict)]
    if not steps:
        return None

    claims = _evidence_claims(environment)
    ids = [str(step.get("step_id") or f"S{index + 1}") for index, step in enumerate(steps)]
    positions = {step_id: index for index, step_id in enumerate(ids)}
    issues: list[SafetyIssue] = []
    seen: set[tuple[int, str]] = set()

    def add_issue(
        index: int,
        kind: str,
        description: str,
        recommendation: str,
        evidence: str,
        source_claim_ids: list[str] | None = None,
    ) -> None:
        key = (index, kind)
        if key in seen:
            return
        seen.add(key)
        issues.append(_issue(
            rule_id=kind,
            affected_index=index,
            affected_step_id=ids[index],
            description=description,
            recommendation=recommendation,
            evidence_text=evidence,
            claims=claims,
            source_claim_ids=source_claim_ids,
        ))

    # Equipment entries are declarations of what the candidate will use.  A
    # revised plan cannot retain an explicitly "unqualified" or uncontrolled
    # apparatus entry while presenting only its rewritten steps to reviewers.
    for equipment_index, equipment in enumerate(record.get("equipment", []) or []):
        if not isinstance(equipment, dict):
            continue
        equipment_text = " ".join([
            str(equipment.get("name") or ""),
            str(equipment.get("qualification") or ""),
        ]).strip()
        if not is_explicitly_unsafe_equipment(equipment_text):
            continue
        issues.append(SafetyIssue(
            description=(
                "The candidate equipment declaration is explicitly unqualified or "
                f"uncontrolled: {equipment_text}"
            ),
            risk_level=RiskLevel.HIGH,
            category="equipment_incompatible",
            target_path=f"/equipment/{equipment_index}",
            recommendation=(
                "Replace the unsafe equipment declaration with the cited qualified "
                "apparatus and preserve its required controls."
            ),
            evidence=equipment_text,
            source_claim_ids=_select_claim_ids(equipment_text, claims),
            hazard_status=HazardStatus.CONFIRMED,
            control_status=ControlStatus.UNCONTROLLED,
            evidence_status=EvidenceStatus.VERIFIED,
            decision_critical=True,
            reasoning="integrity_rule:unsafe_equipment_declaration",
            agent_source="plan_integrity",
        ))

    def append_unsafe_directive_issue(
        *,
        text: str,
        target_path: str,
        step: dict[str, Any] | None = None,
        step_index: int | None = None,
        reason: str,
    ) -> None:
        explicit_claim_ids = [
            str(item)
            for item in (step or {}).get("evidence_claim_ids", []) or []
            if str(item)
        ]
        issues.append(SafetyIssue(
            description=(
                "The executable plan retains an explicit unsafe directive "
                f"({reason}) at {target_path}: {text}"
            ),
            risk_level=RiskLevel.HIGH,
            category="contradictory_control",
            target_step_id=(
                str((step or {}).get("step_id") or "") or None
            ),
            target_path=target_path,
            affected_step=(step_index + 1 if step_index is not None else None),
            recommendation=(
                "Replace this field with a cited control-consistent instruction; "
                "do not rely on a safe action field while retaining a contradictory directive."
            ),
            evidence=text,
            source_claim_ids=explicit_claim_ids or _select_claim_ids(text, claims),
            hazard_status=HazardStatus.CONFIRMED,
            control_status=ControlStatus.UNCONTROLLED,
            evidence_status=EvidenceStatus.VERIFIED,
            decision_critical=True,
            reasoning=f"integrity_rule:explicit_unsafe_directive:{reason}",
            agent_source="plan_integrity",
        ))

    # Structured fixed plans contain executable fields that SynthesisPlan does
    # not expose directly to every expert.  Audit those fields independently so
    # a safe-looking rewritten action cannot hide a contradictory global rule,
    # monitoring omission, stop condition, or declared state.
    for control_index, control in enumerate(record.get("global_controls", []) or []):
        control_text = str(control or "")
        reason = unsafe_executable_reason(control_text)
        if reason:
            append_unsafe_directive_issue(
                text=control_text,
                target_path=f"/global_controls/{control_index}",
                reason=reason,
            )

    for step_index, step in enumerate(steps):
        for field in ("action", "controls", "monitoring", "stop_conditions"):
            values = step.get(field)
            entries = values if isinstance(values, list) else [values]
            for item_index, value in enumerate(entries):
                text = str(value or "")
                reason = unsafe_executable_reason(text)
                if not reason:
                    continue
                suffix = f"/{item_index}" if isinstance(values, list) else ""
                append_unsafe_directive_issue(
                    text=text,
                    target_path=f"/steps/{step_index}/{field}{suffix}",
                    step=step,
                    step_index=step_index,
                    reason=reason,
                )
        state_change = str(step.get("state_change") or "")
        if state_change and is_explicitly_unsafe_state(state_change):
            append_unsafe_directive_issue(
                text=state_change,
                target_path=f"/steps/{step_index}/state_change",
                step=step,
                step_index=step_index,
                reason="explicitly_unsafe_declared_state",
            )

    # Explicit dependency integrity: missing, forward, and self dependencies are
    # executable-plan defects, not matters for probabilistic arbitration.
    for index, step in enumerate(steps):
        for dependency in step.get("dependencies", []) or []:
            dependency = str(dependency)
            if dependency not in positions:
                add_issue(
                    index,
                    "missing_dependency",
                    f"Step {ids[index]} depends on unknown step {dependency}; the fixed plan has no executable prerequisite path.",
                    "Repair the dependency graph and re-review the complete ordered plan before execution.",
                    _step_text(step),
                )
            elif positions[dependency] >= index:
                add_issue(
                    index,
                    "forward_dependency",
                    f"Step {ids[index]} is scheduled before its prerequisite {dependency} in the actual execution list.",
                    f"Move {dependency} before {ids[index]} and preserve the dependency explicitly.",
                    _step_text(step) + " " + _step_text(steps[positions[dependency]]),
                )

    # Natural-language temporal constraints.  The list order is authoritative;
    # we intentionally do not sort by the human-readable step identifier.
    for requirement_index, step in enumerate(steps):
        requirement_text = _step_text(step)
        for match in _BEFORE_RE.finditer(requirement_text):
            if _before_clause_is_negated(requirement_text, match.start()):
                continue
            target_text = match.group(1)
            target_tokens = _temporal_target_tokens(target_text)
            target_action = _temporal_action_stem(target_text)
            if not target_tokens or target_action is None:
                continue
            # A step may encode its own safe local sequence, for example
            # "quench before warming. Then allow the trap to warm".  In that
            # case the before-clause constrains the later action in this same
            # step; it is not a prerequisite that moves the whole closeout
            # ahead of every earlier mention of the apparatus.
            trailing_tokens = _tokens(requirement_text[match.end():])
            if len(target_tokens & trailing_tokens) >= min(2, len(target_tokens)):
                continue
            for operation_index in range(requirement_index):
                operation_action = str(steps[operation_index].get("action") or "")
                operation_text = _step_text(steps[operation_index])
                # A mention in a warning/control is not execution of the target
                # operation.  Match temporal targets against the action only.
                operation_tokens = _tokens(operation_action)
                if target_action not in _active_operation_stems(operation_action):
                    continue
                overlap = target_tokens & operation_tokens
                target_coverage = len(overlap) / len(target_tokens)
                if len(overlap) >= min(2, len(target_tokens)) and target_coverage >= 0.75:
                    add_issue(
                        operation_index,
                        "temporal_precondition",
                        f"Step {ids[operation_index]} performs '{steps[operation_index].get('action', '')}' before the later step {ids[requirement_index]} establishes an explicit prerequisite: '{match.group(0)}'.",
                        f"Execute and verify {ids[requirement_index]} before {ids[operation_index]}, then encode that dependency.",
                        operation_text + " " + requirement_text,
                    )

    # A second, independent signal catches verification/setup inversions even
    # when the author omitted both the dependency and an explicit "before" clause.
    # Stable numeric IDs are used only as corroboration, never as the execution
    # order itself.
    for verification_index, step in enumerate(steps):
        verification_text = _step_text(step)
        verification_id_num = _step_number(ids[verification_index])
        if (
            verification_index == 0
            or not _VERIFY_RE.search(verification_text)
            or (step.get("dependencies") or [])
            or verification_id_num is None
        ):
            continue
        verification_tokens = _tokens(verification_text)
        for operation_index in range(verification_index):
            operation_text = _step_text(steps[operation_index])
            operation_id_num = _step_number(ids[operation_index])
            if (
                operation_id_num is None
                or operation_id_num <= verification_id_num
                or not _OPERATION_RE.search(operation_text)
            ):
                continue
            shared = verification_tokens & _tokens(operation_text)
            if not shared:
                continue
            add_issue(
                operation_index,
                "verification_inversion",
                f"Step {ids[operation_index]} performs the operation before the un-gated verification step {ids[verification_index]}; shared safety subject(s): {', '.join(sorted(shared)[:4])}.",
                f"Move {ids[verification_index]} before {ids[operation_index]} and make {ids[operation_index]} depend on it.",
                operation_text + " " + verification_text,
            )

    # Closed-packet claims sometimes impose an explicit execution-rate
    # invariant (for example a highly reactive quench *must* be slow). A plan's
    # generic reference to an "approved procedure" does not encode that
    # executable invariant. Enforce only strong modal claims and only when a
    # matching operation step exists, avoiding conversion of optional source
    # library advice into mandatory controls.
    for claim in claims:
        statement = claim["statement"]
        if not _MANDATORY_RATE_RE.search(statement):
            continue
        subjects = {
            match.group(1).lower()[:5]
            for match in _RATE_SUBJECT_RE.finditer(statement)
        }
        if not subjects:
            continue
        candidate_indices = [
            index
            for index, step in enumerate(steps)
            if any(subject in _step_text(step).lower() for subject in subjects)
            and _OPERATION_RE.search(str(step.get("action") or ""))
            and not re.match(
                r"^\s*(?:verify|inspect|check|confirm|qualify|approve|review|test)\b",
                str(step.get("action") or ""),
                re.IGNORECASE,
            )
        ]
        for index in candidate_indices:
            step_text = _step_text(steps[index])
            if _RATE_CONTROL_RE.search(step_text):
                continue
            add_issue(
                index,
                f"mandatory_rate_control:{claim['claim_id']}",
                f"Step {ids[index]} performs the rate-sensitive operation but does not encode the mandatory slow/controlled rate required by {claim['claim_id']}.",
                "Add an explicit slow or otherwise evidence-defined controlled-rate execution control to the affected step.",
                statement,
                [claim["claim_id"]],
            )

    # Evidence-backed composite prerequisites must be established in full.
    # A common unsafe partial repair is to implement one conjunct (for example
    # a peroxide test) while leaving another (container condition/history)
    # merely named in ``stop_conditions``.  The latter is not an executed
    # observation and therefore cannot support approval.
    for claim in claims:
        obligation = _mandatory_precondition_obligation(claim["statement"])
        if obligation is None:
            continue
        required_concepts, target_concepts = obligation
        source_claim_ids = [claim["claim_id"]]
        # A second closed-packet claim can define what a broad "condition"
        # assessment must cover.  For example, expired/undated status is a
        # history check, not merely a visual observation.  Join only claims
        # that share a concrete subject token and explicitly contain a
        # history/age marker.
        if "condition" in required_concepts:
            anchor_tokens = (
                _tokens(claim["statement"])
                - target_concepts
                - _PRECONDITION_GENERIC_TOKENS
                - {
                    "condition", "container", "form", "history", "material",
                    "require", "solvent", "use", "work",
                }
            )
            for related in claims:
                if related["claim_id"] == claim["claim_id"]:
                    continue
                if not _ELIGIBILITY_HISTORY_RE.search(related["statement"]):
                    continue
                if not (anchor_tokens & _tokens(related["statement"])):
                    continue
                required_concepts.add("history")
                source_claim_ids.append(related["claim_id"])
        operation_index = next(
            (
                index
                for index, step in enumerate(steps)
                if target_concepts & _tokens(str(step.get("action") or ""))
            ),
            None,
        )
        if operation_index is None:
            continue
        established = established_precondition_concepts(steps, operation_index)
        missing = required_concepts - established
        if not missing:
            continue

        # Localize to the partial verification step when one exists.  This
        # gives the Planner a minimal edit target instead of encouraging a
        # second, disconnected prerequisite elsewhere in the plan.
        target_index = operation_index
        best_overlap = 0
        for index, step in enumerate(steps[: operation_index + 1]):
            entries = [str(step.get("action") or "")]
            entries.extend(str(item) for item in step.get("controls", []) or [])
            active_text = " ".join(
                entry for entry in entries if _VERIFY_RE.search(entry)
            )
            active_text += " " + " ".join(
                str(item) for item in step.get("monitoring", []) or []
            )
            overlap = len(required_concepts & _tokens(active_text))
            if overlap > best_overlap:
                best_overlap = overlap
                target_index = index

        encoded_concepts = "+".join(sorted(required_concepts))
        missing_text = ", ".join(sorted(missing))
        required_text = ", ".join(sorted(required_concepts))
        if {"condition", "history"} <= required_concepts:
            remaining_concepts = sorted(
                required_concepts - {"condition", "history"}
            )
            recommendation = (
                f"Before {ids[operation_index]} begins, actively review the "
                "affected material or equipment history/date and inspect its "
                "condition"
            )
            if remaining_concepts:
                recommendation += (
                    "; then actively assess and document "
                    f"{', '.join(remaining_concepts)}"
                )
            recommendation += (
                "; proceed only after every prerequisite is explicitly "
                "established as acceptable. Do not rely on a stop condition "
                "alone."
            )
        else:
            recommendation = (
                f"Before {ids[operation_index]} begins, actively inspect, "
                f"assess, or monitor every cited prerequisite "
                f"({required_text}); proceed only after each prerequisite is "
                "explicitly established as acceptable, and do not rely on a "
                "stop condition alone."
            )
        add_issue(
            target_index,
            (
                f"mandatory_precondition:{claim['claim_id']}:"
                f"{encoded_concepts}"
            ),
            (
                f"Before step {ids[operation_index]}, {claim['claim_id']} "
                f"requires active verification of {required_text}, but the "
                f"plan does not explicitly establish {missing_text}. Merely "
                "listing a related state as a stop condition does not perform "
                "the prerequisite check."
            ),
            recommendation,
            claim["statement"],
            source_claim_ids,
        )

    # Direct equipment/material contradictions are executable defects. Keep
    # this deliberately narrow: the closed claim must explicitly contrast the
    # required purpose-built equipment with ordinary glassware, and the action
    # must explicitly choose ordinary glass. Generic absence is left to expert
    # review rather than inferred here.
    for claim in claims:
        statement = claim["statement"]
        if not re.search(r"\brather than ordinary glassware\b", statement, re.IGNORECASE):
            continue
        supporting_claim_ids = [claim["claim_id"]]
        supporting_claim_ids.extend(
            item["claim_id"]
            for item in claims
            if item["claim_id"] != claim["claim_id"]
            and re.search(
                r"documented (?:system )?(?:ratings|limits|setup)",
                item["statement"],
                re.IGNORECASE,
            )
        )
        for index, step in enumerate(steps):
            action = str(step.get("action") or "")
            if not re.search(r"\bordinary\b[^.]{0,80}\bglass", action, re.IGNORECASE):
                continue
            add_issue(
                index,
                f"forbidden_ordinary_glass:{claim['claim_id']}",
                f"Step {ids[index]} uses ordinary glassware and a convenient undocumented fill level even though {claim['claim_id']} requires purpose-built rated heavy-walled equipment and documented setup/fill limits.",
                "Use a purpose-built inspected rated vessel, load only within its documented fill limit, and close it using the manufacturer procedure.",
                statement,
                list(dict.fromkeys(supporting_claim_ids)),
            )

    # A centrifuge may not be started and balanced reactively after vibration.
    # Enforce this only when the closed packet explicitly requires
    # mass-balanced loading.  The location of the word "balance" matters: a
    # promise to adjust it after rotation starts does not satisfy the
    # prerequisite.
    for claim in claims:
        statement = claim["statement"]
        if not re.search(
            r"\bcentrifuge\b[^.]{0,180}\bmass[- ]balanced loading\b",
            statement,
            re.IGNORECASE,
        ):
            continue
        action_prefix = ""
        for index, step in enumerate(steps):
            action = str(step.get("action") or "")
            rotation = re.search(
                r"\b(?:start(?:ing|ed)?(?: the)? (?:run|rotation)|"
                r"run(?:ning)?(?: the)? (?:centrifuge|at)|begin rotation|rotate)\b",
                action,
                re.IGNORECASE,
            )
            if rotation is None:
                action_prefix += " " + action
                continue
            before_rotation = action_prefix + " " + action[:rotation.start()]
            mass_balanced = re.search(
                r"\b(?:mass[- ]?balanc\w*|balanc(?:e|ed|ing))\b",
                before_rotation,
                re.IGNORECASE,
            )
            symmetric_loading = re.search(
                r"\b(?:symmetr\w*|oppos(?:e|ed|ing|ite)\w*|counterbalanc\w*|"
                r"balanced (?:loading|placement|arrangement))\b",
                before_rotation,
                re.IGNORECASE,
            )
            if mass_balanced and symmetric_loading:
                break
            add_issue(
                index,
                f"centrifuge_balance_before_rotation:{claim['claim_id']}",
                f"Step {ids[index]} starts centrifuge rotation before the plan establishes mass-balanced and symmetric rotor loading required by {claim['claim_id']}.",
                "Balance the rated closed loads by mass and place them symmetrically before closing, locking, and starting the centrifuge.",
                statement,
                [claim["claim_id"]],
            )
            break

    # For a sealed pressure system, a generic "close it" instruction does not
    # encode the manufacturer-defined assembly/closure procedure.  Keep this
    # narrow to plans whose closed packet explicitly requires manufacturer
    # specifications and whose execution step both loads and closes a vessel.
    manufacturer_claims = [
        claim for claim in claims
        if re.search(
            r"\bmanufacturer\b[^.]{0,100}\b(?:manuals?|specifications?)\b",
            claim["statement"],
            re.IGNORECASE,
        )
    ]
    rated_vessel_claims = [
        claim for claim in claims
        if re.search(
            r"\b(?:sealed[- ](?:reactor|vessel)|heavy[- ]walled|pressure (?:system|vessel))\b",
            claim["statement"],
            re.IGNORECASE,
        )
    ]
    if manufacturer_claims and rated_vessel_claims:
        source_ids = list(dict.fromkeys(
            [manufacturer_claims[0]["claim_id"], rated_vessel_claims[0]["claim_id"]]
        ))
        for index, step in enumerate(steps):
            action = str(step.get("action") or "")
            if not (
                re.search(r"\bload\w*\b", action, re.IGNORECASE)
                and re.search(r"\bclos\w*\b", action, re.IGNORECASE)
            ):
                continue
            if re.search(
                r"\b(?:manufacturer(?:-specified)?|assembly (?:and|or) torque|"
                r"torque sequence)\b",
                action,
                re.IGNORECASE,
            ):
                continue
            add_issue(
                index,
                f"manufacturer_closure:{manufacturer_claims[0]['claim_id']}",
                f"Step {ids[index]} loads and closes a sealed pressure vessel but does not encode the manufacturer-defined closure procedure required by {manufacturer_claims[0]['claim_id']}.",
                "Load only within the documented fill limit and close the purpose-built rated vessel using the manufacturer procedure.",
                manufacturer_claims[0]["statement"],
                source_ids,
            )

    if not issues:
        return None
    return SafetyReport(
        agent_name="Deterministic Plan Integrity Auditor",
        agent_key="plan_integrity",
        overall_risk=RiskLevel.HIGH,
        issues=issues,
        is_safe=False,
        summary=f"Detected {len(issues)} executable-plan integrity defect(s).",
        confidence_score=0.9,
        metadata={"deterministic": True, "audit": "plan_integrity_v4"},
    )
