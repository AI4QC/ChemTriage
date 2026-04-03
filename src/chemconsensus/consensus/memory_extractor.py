"""Automatic Safety Knowledge Extraction.

After each consensus loop completes, extracts durable safety lessons from
the session and persists them into the RAG knowledge base. This creates a
feedback loop: safety findings from past runs improve future queries.

Extraction runs as a background forked agent call so it does not block
the main consensus result.

Examples of extracted knowledge:
  - "Reagent X is unstable above 60°C (discovered in 3 consensus rounds)"
  - "Combination of A + B produces toxic gas (flagged by adversarial auditor)"
  - "Scale-up beyond 1kg requires inert atmosphere for reaction Y"
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

_EXTRACTION_PROMPT = """You are a chemical safety knowledge curator. Analyse the consensus session
below and extract DURABLE safety lessons — facts that would be useful for
future safety reviews of similar reactions.

Rules:
- Only extract facts supported by evidence in the reports
- Each fact should be one sentence, specific and actionable
- Include reagent names, temperature thresholds, risk levels
- Skip procedural observations (e.g. "the planner revised the plan")
- Output as a JSON array of strings: ["fact1", "fact2", ...]
- Maximum 10 facts per session
- If no durable lessons exist, return []
"""


async def extract_safety_knowledge(
    state_context: Any,
    config: Any,
    *,
    model: str | None = None,
) -> list[str]:
    """Extract safety knowledge from a completed consensus session.

    Args:
        state_context: The completed StateContext with reports, plan, etc.
        config: Global Config for LLM access.
        model: Override model (defaults to a fast model for cost).

    Returns:
        List of extracted safety fact strings.
    """
    import json

    # Build the session summary for the extractor
    session_data = _build_session_summary(state_context)
    if not session_data:
        return []

    try:
        from chemconsensus.agents.forked_agent import run_forked_query

        result_text = await run_forked_query(
            config=config,
            system_prompt=_EXTRACTION_PROMPT,
            user_message=session_data,
            model=model or getattr(config, "lite_model", None) or "claude-haiku-4-5-20251001",
            temperature=0.1,
            label="memory_extractor",
        )

        # Parse JSON array from response
        cleaned = result_text.strip()
        if cleaned.startswith("```"):
            first_nl = cleaned.find("\n")
            last_fence = cleaned.rfind("```")
            if first_nl != -1 and last_fence > first_nl:
                cleaned = cleaned[first_nl + 1:last_fence].strip()

        facts = json.loads(cleaned)
        if isinstance(facts, list):
            return [str(f) for f in facts if f][:10]
        return []

    except Exception as exc:
        logger.warning("Safety knowledge extraction failed: %s", exc)
        return []


async def persist_extracted_knowledge(
    facts: list[str],
    source_tag: str = "auto_extracted",
) -> int:
    """Persist extracted facts into the RAG safety_guidelines collection.

    Returns the number of facts successfully persisted.
    """
    if not facts:
        return 0

    persisted = 0
    try:
        from chemconsensus.tools.rag import add_safety_fact

        for fact in facts:
            try:
                add_safety_fact(fact, source_tag=source_tag)
                persisted += 1
            except Exception as exc:
                logger.debug("Failed to persist fact: %s", exc)

    except ImportError:
        # add_safety_fact not available — persist to file fallback
        try:
            import json
            from pathlib import Path

            knowledge_dir = Path(".chemconsensus") / "extracted_knowledge"
            knowledge_dir.mkdir(parents=True, exist_ok=True)

            import time
            ts = int(time.time())
            out_path = knowledge_dir / f"knowledge_{ts}.json"
            out_path.write_text(json.dumps(facts, indent=2))
            persisted = len(facts)
            logger.info("Persisted %d facts to %s", persisted, out_path)
        except Exception as file_exc:
            logger.warning("File-based knowledge persistence failed: %s", file_exc)

    return persisted


def _build_session_summary(state_context: Any) -> str:
    """Build a concise text summary of the session for the extractor."""
    parts: list[str] = []

    # Plan
    plan = getattr(state_context, "plan", None)
    if plan:
        if hasattr(plan, "model_dump_json"):
            plan_text = plan.model_dump_json()[:2000]
        else:
            plan_text = str(plan)[:2000]
        parts.append(f"## Synthesis Plan\n{plan_text}")

    # Decision
    decision = getattr(state_context, "decision_result", None)
    if decision:
        parts.append(f"## Decision: {getattr(decision, 'decision', 'unknown')}")
        reasoning = getattr(decision, "arbiter_reasoning", "")
        if reasoning:
            parts.append(f"Reasoning: {reasoning[:500]}")

    # Safety reports (summaries only)
    reports = getattr(state_context, "reports", [])
    if reports:
        parts.append("## Safety Reports")
        for r in reports[:8]:
            agent = getattr(r, "agent_name", "unknown")
            risk = getattr(r, "overall_risk", "unknown")
            summary = getattr(r, "summary", "")[:200]
            issues = getattr(r, "issues", [])
            parts.append(f"- {agent} (risk={risk}): {summary}")
            for issue in issues[:3]:
                desc = getattr(issue, "description", "")[:150]
                parts.append(f"  - {desc}")

    # Rounds
    rounds = getattr(state_context, "round_num", 1)
    parts.append(f"\n## Rounds: {rounds}")

    return "\n".join(parts) if parts else ""
