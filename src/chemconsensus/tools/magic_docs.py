"""Magic Docs — Auto-Maintained Safety Documentation.

Files marked with ``# MAGIC DOC: <title>`` are automatically updated by a
background agent after each consensus round. The agent appends new safety
findings discovered during the session.

This creates living documentation that evolves with the project's safety
knowledge base — a complement to the RAG-based memory extraction.

Usage:
  1. Create a file with the header ``# MAGIC DOC: Safety Patterns``
  2. Run consensus as usual
  3. After each round, the magic doc is updated with new findings

The update runs as a low-priority background task and never blocks the
main consensus loop.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Header pattern: # MAGIC DOC: <title>
_MAGIC_DOC_PATTERN = re.compile(r"^#\s*MAGIC\s+DOC:\s*(.+)$", re.MULTILINE | re.IGNORECASE)

_UPDATE_PROMPT = """You maintain a living safety documentation file. Given new safety findings
from a consensus round, update the document by APPENDING new information
under appropriate sections. Do NOT remove existing content. Keep the
original header intact.

Rules:
- Add new findings under existing sections or create new sections as needed
- Use bullet points for individual findings
- Include reagent names, temperatures, risk levels where available
- Date-stamp new additions with the round number
- Keep total document under 2000 words
- Output the COMPLETE updated document
"""


class MagicDocManager:
    """Manages auto-updated documentation files."""

    def __init__(self, search_dirs: list[Path] | None = None) -> None:
        self._docs: dict[str, Path] = {}
        self._search_dirs = search_dirs or [Path("."), Path("docs")]

    def scan(self) -> dict[str, Path]:
        """Scan for magic doc files and return {title: path} mapping."""
        self._docs.clear()

        for search_dir in self._search_dirs:
            if not search_dir.exists():
                continue
            for md_file in search_dir.glob("**/*.md"):
                try:
                    content = md_file.read_text(encoding="utf-8")[:500]
                    match = _MAGIC_DOC_PATTERN.search(content)
                    if match:
                        title = match.group(1).strip()
                        self._docs[title] = md_file
                        logger.debug("Found magic doc: '%s' at %s", title, md_file)
                except Exception as exc:
                    logger.debug("Failed to read %s: %s", md_file, exc)

        return dict(self._docs)

    async def update_all(
        self,
        state_context: Any,
        config: Any,
        round_num: int = 0,
    ) -> int:
        """Update all magic docs with findings from the current state.

        Returns the number of documents updated.
        """
        if not self._docs:
            self.scan()

        if not self._docs:
            return 0

        findings = _extract_findings(state_context, round_num)
        if not findings:
            return 0

        updated = 0
        for title, path in self._docs.items():
            try:
                success = await self._update_one(path, title, findings, config)
                if success:
                    updated += 1
            except Exception as exc:
                logger.debug("Failed to update magic doc '%s': %s", title, exc)

        return updated

    async def _update_one(
        self,
        path: Path,
        title: str,
        findings: str,
        config: Any,
    ) -> bool:
        """Update a single magic doc file."""
        try:
            current_content = path.read_text(encoding="utf-8")
        except Exception:
            return False

        try:
            from chemconsensus.agents.forked_agent import run_forked_query

            user_msg = (
                f"Current document:\n```\n{current_content[:3000]}\n```\n\n"
                f"New findings from this round:\n{findings}\n\n"
                "Output the complete updated document."
            )

            updated = await run_forked_query(
                config=config,
                system_prompt=_UPDATE_PROMPT,
                user_message=user_msg,
                model=getattr(config, "lite_model", None) or "claude-haiku-4-5-20251001",
                temperature=0.2,
                label=f"magic_doc_{title[:20]}",
            )

            # Strip markdown fences if present
            cleaned = updated.strip()
            if cleaned.startswith("```"):
                first_nl = cleaned.find("\n")
                last_fence = cleaned.rfind("```")
                if first_nl != -1 and last_fence > first_nl:
                    cleaned = cleaned[first_nl + 1:last_fence].strip()

            # Validate the header is preserved
            if not _MAGIC_DOC_PATTERN.search(cleaned):
                logger.warning("Magic doc update dropped header — skipping")
                return False

            path.write_text(cleaned, encoding="utf-8")
            logger.info("Updated magic doc: %s", path)
            return True

        except Exception as exc:
            logger.warning("Magic doc LLM update failed for '%s': %s", title, exc)
            return False


def _extract_findings(state_context: Any, round_num: int) -> str:
    """Extract safety findings from state context for magic doc update."""
    parts: list[str] = []

    reports = getattr(state_context, "reports", [])
    for r in reports[:6]:
        agent = getattr(r, "agent_name", "unknown")
        summary = getattr(r, "summary", "")[:200]
        risk = getattr(r, "overall_risk", "unknown")
        if summary:
            parts.append(f"- [{agent}, risk={risk}] {summary}")

        for issue in getattr(r, "issues", [])[:2]:
            desc = getattr(issue, "description", "")[:150]
            rec = getattr(issue, "recommendation", "")[:100]
            if desc:
                parts.append(f"  - Issue: {desc}")
            if rec:
                parts.append(f"    Recommendation: {rec}")

    decision = getattr(state_context, "decision_result", None)
    if decision:
        d = getattr(decision, "decision", "unknown")
        parts.append(f"\nDecision: {d} (round {round_num})")

    return "\n".join(parts) if parts else ""
