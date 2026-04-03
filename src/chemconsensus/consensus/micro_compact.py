"""Tool Result Micro-Compaction.

Incrementally compacts large tool outputs between consensus rounds to keep
context within budget. Unlike full auto-compact (which is a last resort),
micro-compaction runs after every round and targets specific result types:

  - Simulation trajectories → keep only last N steps + summary metrics
  - PubChem JSON payloads → strip to name/CAS/hazard codes
  - RAG snippet collections → deduplicate and cap at top-K
  - Prior safety reports → replace with one-line digests after consumption

Design: each compactor is a pure function (old_data → compacted_data) with
a token estimate. The orchestrator runs all applicable compactors and stops
when estimated tokens drop below the target threshold.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

# Sentinel replacing cleared content
CLEARED_MARKER = "[Cleared — consumed in prior round]"

_CHARS_PER_TOKEN = 3.5


@dataclass
class MicroCompactResult:
    """Result of a micro-compaction pass."""
    tokens_before: int
    tokens_after: int
    fields_compacted: list[str]


def _estimate_tokens(obj: Any) -> int:
    """Rough token estimate from object size."""
    try:
        import json
        text = json.dumps(obj, default=str)
    except Exception:
        text = str(obj)
    return max(1, int(len(text) / _CHARS_PER_TOKEN))


def compact_trajectory(trajectory: list[dict[str, Any]], keep_last: int = 3) -> list[dict[str, Any]]:
    """Keep only the last N trajectory steps, summarising earlier ones.

    Each step retains temperature_c and q_gen_w; everything else is dropped.
    """
    if len(trajectory) <= keep_last:
        return trajectory

    summary_step = {
        "step": "summary",
        "original_steps": len(trajectory) - keep_last,
        "max_temperature_c": max(
            (s.get("temperature_c", 0) for s in trajectory[:-keep_last]), default=0
        ),
        "max_q_gen_w": max(
            (s.get("q_gen_w", s.get("q_gen_W", 0)) for s in trajectory[:-keep_last]),
            default=0,
        ),
    }
    return [summary_step] + trajectory[-keep_last:]


def compact_pubchem_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Strip PubChem response to safety-critical fields only."""
    if not isinstance(payload, dict):
        return payload

    keep_keys = {
        "name", "iupac_name", "cas", "molecular_formula", "molecular_weight",
        "ghs_hazard_codes", "hazard_statements", "signal_word",
        "smiles", "inchi",
    }
    return {k: v for k, v in payload.items() if k in keep_keys}


def compact_reports_to_digests(reports: list[Any]) -> list[dict[str, str]]:
    """Reduce full SafetyReport objects to one-line digests."""
    digests = []
    for r in reports:
        agent = getattr(r, "agent_name", "unknown")
        risk = getattr(r, "overall_risk", "unknown")
        summary = getattr(r, "summary", "")[:120]
        n_issues = len(getattr(r, "issues", []))
        digests.append({
            "agent": agent,
            "risk": str(risk),
            "issues": n_issues,
            "summary": summary,
        })
    return digests


def compact_rag_snippets(snippets: list[str], max_keep: int = 5) -> list[str]:
    """Deduplicate and cap RAG snippets."""
    seen: set[str] = set()
    unique: list[str] = []
    for s in snippets:
        key = s.strip().lower()[:100]
        if key not in seen:
            seen.add(key)
            unique.append(s)
    return unique[:max_keep]


def run_micro_compact(state_context: Any, *, keep_trajectory_steps: int = 3) -> MicroCompactResult:
    """Run micro-compaction on a StateContext, mutating it in place.

    Returns a MicroCompactResult with before/after token estimates.
    """
    fields_compacted: list[str] = []
    tokens_before = 0
    tokens_after = 0

    # Trajectory
    trajectory = getattr(state_context, "trajectory", [])
    if trajectory and len(trajectory) > keep_trajectory_steps:
        before = _estimate_tokens(trajectory)
        state_context.trajectory = compact_trajectory(trajectory, keep_trajectory_steps)
        after = _estimate_tokens(state_context.trajectory)
        tokens_before += before
        tokens_after += after
        fields_compacted.append("trajectory")
    elif trajectory:
        tokens_before += _estimate_tokens(trajectory)
        tokens_after += _estimate_tokens(trajectory)

    # Experimental priors (may contain raw PubChem data)
    priors = getattr(state_context, "experimental_priors", None)
    if isinstance(priors, dict):
        before = _estimate_tokens(priors)
        # Compact any nested PubChem payloads
        if "raw_pubchem" in priors:
            if isinstance(priors["raw_pubchem"], list):
                priors["raw_pubchem"] = [
                    compact_pubchem_payload(p) for p in priors["raw_pubchem"]
                ]
            elif isinstance(priors["raw_pubchem"], dict):
                priors["raw_pubchem"] = compact_pubchem_payload(priors["raw_pubchem"])
            fields_compacted.append("experimental_priors.raw_pubchem")
        after = _estimate_tokens(priors)
        tokens_before += before
        tokens_after += after

    # Round digests from previous rounds (already digested)
    digests = getattr(state_context, "round_digests", [])
    if digests:
        tokens_before += _estimate_tokens(digests)
        tokens_after += _estimate_tokens(digests)

    # History (old reports from prior rounds)
    history = getattr(state_context, "history", [])
    if len(history) > 2:
        before = _estimate_tokens(history)
        # Keep only last 2 history entries in full
        state_context.history = history[-2:]
        after = _estimate_tokens(state_context.history)
        tokens_before += before
        tokens_after += after
        fields_compacted.append("history")

    result = MicroCompactResult(
        tokens_before=tokens_before,
        tokens_after=tokens_after,
        fields_compacted=fields_compacted,
    )

    if fields_compacted:
        saved = tokens_before - tokens_after
        logger.info(
            "MicroCompact: %d → %d tokens (saved ~%d). Fields: %s",
            tokens_before, tokens_after, saved, ", ".join(fields_compacted),
        )

    return result
