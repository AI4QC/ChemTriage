"""Shared policy for live evidence enrichment.

Benchmark records may carry a closed evidence packet.  In that mode, or when
the operator disables external search globally, PubChem/RAG/literature calls
must not run: they would both contaminate the evidence boundary and can turn
model-generated placeholders into expensive network lookups.
"""

from __future__ import annotations

from typing import Any


def external_evidence_allowed(config: Any, environment: Any | None = None) -> bool:
    """Return whether live evidence lookup is admissible for this request."""

    if bool(getattr(config, "disable_external_search", False)):
        return False
    conditions = getattr(environment, "scenario_conditions", None) or {}
    packet = conditions.get("benchmark_evidence") if isinstance(conditions, dict) else None
    return not (
        isinstance(packet, dict)
        and packet.get("mode") == "closed_evidence_packet"
    )
