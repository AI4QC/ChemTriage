"""Auto-compact: token-threshold-based context compression for the consensus loop.

When the accumulated context (agent reports, simulation trajectories,
experimental priors, rejection history) approaches the model's context window
limit, this module compresses earlier rounds into structured summaries —
preserving critical safety signals while freeing token budget for new reasoning.

Key features:
  - Tiered thresholds: WARNING (70%), COMPRESS (85%), BLOCKING (95%)
  - Circuit breaker: 3 consecutive compression failures → stop retrying
  - LLM-based summarization with chemistry-aware prompts
  - Deterministic fallback when LLM summarization fails
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from chemconsensus.config import Config
from chemconsensus.agents.llm_client import LLMClient

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Constants & types
# ---------------------------------------------------------------------------

# Approximate context windows per model family (input tokens).
# Used when the caller doesn't supply an explicit limit.
MODEL_CONTEXT_WINDOWS: dict[str, int] = {
    "gpt-4-turbo": 128_000,
    "gpt-4o": 128_000,
    "gpt-4": 8_192,
    "gpt-3.5-turbo": 16_385,
    "claude-opus-4-6": 200_000,
    "claude-sonnet-4-6": 200_000,
    "claude-haiku-4-5-20251001": 200_000,
    "deepseek-chat": 64_000,
    "deepseek-coder": 64_000,
}
_DEFAULT_CONTEXT_WINDOW = 128_000

# Chars-per-token heuristic (conservative for English + chemical nomenclature)
_CHARS_PER_TOKEN = 3.5


class AlertLevel(str, Enum):
    """Context pressure alert levels."""
    OK = "ok"
    WARNING = "warning"      # informational — log only
    COMPRESS = "compress"    # trigger auto-summarisation
    BLOCKING = "blocking"    # refuse new agent calls until freed


@dataclass
class CompactionResult:
    """Outcome of a single compaction attempt."""
    success: bool
    tokens_before: int
    tokens_after: int
    alert_level: AlertLevel
    summary_text: str = ""
    error: str | None = None


@dataclass
class _CircuitBreaker:
    """Tracks consecutive compression failures."""
    max_failures: int = 3
    consecutive_failures: int = 0
    tripped: bool = False
    last_failure_ts: float = 0.0

    def record_success(self) -> None:
        self.consecutive_failures = 0

    def record_failure(self) -> None:
        self.consecutive_failures += 1
        self.last_failure_ts = time.time()
        if self.consecutive_failures >= self.max_failures:
            self.tripped = True
            logger.error(
                "Context compaction circuit breaker TRIPPED after %d consecutive failures.",
                self.consecutive_failures,
            )

    def reset(self) -> None:
        self.consecutive_failures = 0
        self.tripped = False


# ---------------------------------------------------------------------------
# Token estimation
# ---------------------------------------------------------------------------

def estimate_tokens(text: str) -> int:
    """Estimate token count from text length.

    Uses a conservative chars-per-token ratio. For precise counting consider
    plugging in ``tiktoken``, but the heuristic is sufficient for threshold
    decisions.
    """
    if not text:
        return 0
    try:
        import tiktoken
        enc = tiktoken.encoding_for_model("gpt-4")
        return len(enc.encode(text))
    except Exception:
        return max(1, int(len(text) / _CHARS_PER_TOKEN))


def estimate_context_tokens(state_context: Any) -> int:
    """Estimate total token footprint of a StateContext object.

    Sums up all major text-bearing fields: reports, trajectory, priors,
    plan, instruction, history, and linter feedback.
    """
    parts: list[str] = []

    # Instruction
    if getattr(state_context, "instruction", None):
        parts.append(str(state_context.instruction))

    # Current plan
    plan = getattr(state_context, "plan", None)
    if plan is not None:
        try:
            parts.append(plan.model_dump_json())
        except Exception:
            parts.append(str(plan))

    # Safety reports (biggest contributor across rounds)
    for report in getattr(state_context, "reports", []) or []:
        try:
            parts.append(report.model_dump_json(exclude={"raw_response"}))
        except Exception:
            parts.append(str(report))

    # Combined report
    combined = getattr(state_context, "combined_report", None)
    if combined is not None:
        try:
            parts.append(combined.model_dump_json(exclude={"raw_response", "sub_reports"}))
        except Exception:
            parts.append(str(combined))

    # Simulation trajectory
    for step in getattr(state_context, "trajectory", []) or []:
        parts.append(str(step))

    # Experimental priors
    priors = getattr(state_context, "experimental_priors", None)
    if priors:
        parts.append(str(priors))

    # Round history (accumulated rejection reasoning etc.)
    for entry in getattr(state_context, "history", []) or []:
        parts.append(str(entry))

    # Linter error
    if getattr(state_context, "linter_error", None):
        parts.append(str(state_context.linter_error))

    blob = "\n".join(parts)
    return estimate_tokens(blob)


def get_context_window(model: str | None) -> int:
    """Look up the context window size for a model name."""
    if not model:
        return _DEFAULT_CONTEXT_WINDOW
    # Exact match
    if model in MODEL_CONTEXT_WINDOWS:
        return MODEL_CONTEXT_WINDOWS[model]
    # Fuzzy substring match
    model_lower = model.lower()
    for key, window in MODEL_CONTEXT_WINDOWS.items():
        if key in model_lower or model_lower in key:
            return window
    return _DEFAULT_CONTEXT_WINDOW


# ---------------------------------------------------------------------------
# Summarisation prompts
# ---------------------------------------------------------------------------

_SUMMARISE_REPORTS_SYSTEM = """\
You are a senior chemistry safety analyst. Your task is to produce a **concise
structured summary** of safety committee reports from previous consensus rounds.

Rules:
1. Preserve ALL critical/high-risk issues with their risk levels.
2. Merge duplicate or near-duplicate issues across agents into single entries.
3. Keep agent attribution for critical findings.
4. Discard verbose reasoning — retain only actionable conclusions.
5. Output valid JSON matching this schema:
{
  "round_summary": "<one-paragraph overview>",
  "critical_issues": [{"agent": "...", "description": "...", "risk_level": "..."}],
  "medium_issues": [{"description": "...", "risk_level": "medium"}],
  "resolved_items": ["..."],
  "key_recommendations": ["..."],
  "token_note": "Compressed from N reports"
}
"""

_SUMMARISE_REPORTS_USER = """\
Compress the following {n_reports} safety reports from round {round_num} into the
structured JSON summary described in the system prompt.

Reports:
{reports_text}
"""


# ---------------------------------------------------------------------------
# ContextCompactor
# ---------------------------------------------------------------------------

class ContextCompactor:
    """Monitors context token usage and auto-compresses when thresholds are hit.

    Designed to sit at the ConsensusEngine / StateContext level and be invoked
    between consensus rounds (after ARBITRATION, before the next REVIEW).

    Usage::

        compactor = ContextCompactor(config)
        level = compactor.check_pressure(state_context, model="gpt-4-turbo")
        if level in (AlertLevel.COMPRESS, AlertLevel.BLOCKING):
            result = await compactor.compact(state_context, model="gpt-4-turbo")
    """

    def __init__(self, config: Config):
        self.config = config
        self._breaker = _CircuitBreaker(
            max_failures=getattr(config, "compact_circuit_breaker_max", 3),
        )
        # Thresholds (fraction of context window)
        self.warning_threshold: float = getattr(config, "compact_warning_threshold", 0.70)
        self.compress_threshold: float = getattr(config, "compact_compress_threshold", 0.85)
        self.blocking_threshold: float = getattr(config, "compact_blocking_threshold", 0.95)

    # ------------------------------------------------------------------ public

    def check_pressure(
        self,
        state_context: Any,
        model: str | None = None,
    ) -> AlertLevel:
        """Evaluate current context pressure against tiered thresholds.

        Returns the highest applicable alert level.
        """
        window = get_context_window(model)
        tokens = estimate_context_tokens(state_context)
        ratio = tokens / window if window > 0 else 0.0

        if ratio >= self.blocking_threshold:
            logger.warning(
                "Context pressure BLOCKING: %d / %d tokens (%.1f%%)",
                tokens, window, ratio * 100,
            )
            return AlertLevel.BLOCKING
        if ratio >= self.compress_threshold:
            logger.warning(
                "Context pressure COMPRESS: %d / %d tokens (%.1f%%)",
                tokens, window, ratio * 100,
            )
            return AlertLevel.COMPRESS
        if ratio >= self.warning_threshold:
            logger.info(
                "Context pressure WARNING: %d / %d tokens (%.1f%%)",
                tokens, window, ratio * 100,
            )
            return AlertLevel.WARNING
        return AlertLevel.OK

    def get_usage_stats(
        self,
        state_context: Any,
        model: str | None = None,
    ) -> dict[str, Any]:
        """Return a snapshot of context usage metrics."""
        window = get_context_window(model)
        tokens = estimate_context_tokens(state_context)
        return {
            "tokens_used": tokens,
            "context_window": window,
            "usage_ratio": round(tokens / window, 4) if window else 0.0,
            "alert_level": self.check_pressure(state_context, model).value,
            "circuit_breaker_tripped": self._breaker.tripped,
        }

    async def compact(
        self,
        state_context: Any,
        model: str | None = None,
        round_num: int | None = None,
    ) -> CompactionResult:
        """Attempt to compress the state context to free token budget.

        Strategy:
          1. Summarise existing reports into a compact JSON digest via LLM.
          2. Replace ``state_context.reports`` with a single synthetic report
             whose summary field contains the digest.
          3. Truncate verbose trajectory data to latest N steps.

        Falls back to a deterministic (non-LLM) compression if the LLM call
        fails, or if the circuit breaker is tripped.
        """
        tokens_before = estimate_context_tokens(state_context)
        rn = round_num or getattr(state_context, "round_num", 1)

        if self._breaker.tripped:
            logger.warning("Circuit breaker is tripped — using deterministic fallback.")
            return self._deterministic_compact(state_context, tokens_before, rn)

        try:
            result = await self._llm_compact(state_context, tokens_before, rn, model)
            if result.success:
                self._breaker.record_success()
            else:
                self._breaker.record_failure()
            return result
        except Exception as exc:
            logger.warning("LLM compaction failed: %s — falling back to deterministic.", exc)
            self._breaker.record_failure()
            return self._deterministic_compact(state_context, tokens_before, rn)

    def reset_circuit_breaker(self) -> None:
        """Manually reset the circuit breaker (e.g. after config change)."""
        self._breaker.reset()

    # ---------------------------------------------------------------- internal

    async def _llm_compact(
        self,
        state_context: Any,
        tokens_before: int,
        round_num: int,
        model: str | None,
    ) -> CompactionResult:
        """Use LLM to produce a structured summary of accumulated reports."""
        reports = getattr(state_context, "reports", []) or []
        if not reports:
            return CompactionResult(
                success=True, tokens_before=tokens_before,
                tokens_after=tokens_before, alert_level=AlertLevel.OK,
                summary_text="No reports to compact.",
            )

        # Serialise reports
        report_texts: list[str] = []
        for r in reports:
            try:
                report_texts.append(r.model_dump_json(indent=1, exclude={"raw_response"}))
            except Exception:
                report_texts.append(str(r))
        reports_blob = "\n---\n".join(report_texts)

        user_msg = _SUMMARISE_REPORTS_USER.format(
            n_reports=len(reports),
            round_num=round_num,
            reports_text=reports_blob,
        )

        client = LLMClient(self.config)
        target_model = model or self.config.safety_model
        summary_text = await client.acall(
            system_prompt=_SUMMARISE_REPORTS_SYSTEM,
            user_message=user_msg,
            model=target_model,
            provider=self.config.provider,
            temperature=0.1,  # low temperature for faithful summarisation
            max_retries=1,    # fast fail — we have the deterministic fallback
        )

        # Apply compression to state_context
        self._apply_summary_to_state(state_context, summary_text, reports, round_num)

        tokens_after = estimate_context_tokens(state_context)
        saved = tokens_before - tokens_after
        logger.info(
            "LLM compaction saved ~%d tokens (%d → %d).", saved, tokens_before, tokens_after,
        )

        return CompactionResult(
            success=True,
            tokens_before=tokens_before,
            tokens_after=tokens_after,
            alert_level=self.check_pressure(state_context, model),
            summary_text=summary_text,
        )

    def _deterministic_compact(
        self,
        state_context: Any,
        tokens_before: int,
        round_num: int,
    ) -> CompactionResult:
        """Rule-based compression without LLM — always succeeds.

        Keeps only critical/high issues from each report and drops verbose
        fields.  Also trims trajectory to latest 3 steps.
        """
        from chemconsensus.models.schemas import (
            RiskLevel, SafetyReport, SafetyIssue,
        )

        reports = getattr(state_context, "reports", []) or []
        if not reports:
            return CompactionResult(
                success=True, tokens_before=tokens_before,
                tokens_after=tokens_before, alert_level=AlertLevel.OK,
                summary_text="Nothing to compact.",
            )

        # Extract only critical & high issues
        kept_issues: list[SafetyIssue] = []
        agent_summaries: list[str] = []
        worst_risk = RiskLevel.LOW
        risk_order = {"low": 0, "medium": 1, "high": 2, "critical": 3}

        for r in reports:
            for issue in r.issues:
                level_val = issue.risk_level.value if hasattr(issue.risk_level, "value") else str(issue.risk_level).lower()
                if risk_order.get(level_val, 0) >= 2:  # HIGH or CRITICAL
                    issue.agent_source = getattr(issue, "agent_source", None) or r.agent_name
                    kept_issues.append(issue)
            if r.summary:
                agent_summaries.append(f"[{r.agent_name}] {r.summary[:120]}")
            r_risk_val = r.overall_risk.value if hasattr(r.overall_risk, "value") else str(r.overall_risk).lower()
            if risk_order.get(r_risk_val, 0) > risk_order.get(
                worst_risk.value if hasattr(worst_risk, "value") else str(worst_risk).lower(), 0
            ):
                worst_risk = r.overall_risk

        is_safe = all(r.is_safe for r in reports)
        summary_text = (
            f"[Compacted Round {round_num}] {len(reports)} reports → "
            f"{len(kept_issues)} high/critical issues retained. "
            + " | ".join(agent_summaries[:5])
        )

        compacted_report = SafetyReport(
            agent_name="AutoCompact (Deterministic)",
            overall_risk=worst_risk,
            issues=kept_issues,
            is_safe=is_safe,
            summary=summary_text,
            metadata={"compacted_from": len(reports), "round": round_num, "method": "deterministic"},
        )

        # Archive full reports into history, replace with compacted version
        history = getattr(state_context, "history", [])
        if history is None:
            history = []
        history.append({
            "type": "auto_compact",
            "round": round_num,
            "method": "deterministic",
            "original_report_count": len(reports),
            "kept_issue_count": len(kept_issues),
        })
        state_context.history = history
        state_context.reports = [compacted_report]
        state_context.combined_report = compacted_report

        # Trim trajectory to latest 3 steps
        traj = getattr(state_context, "trajectory", []) or []
        if len(traj) > 3:
            state_context.trajectory = traj[-3:]

        tokens_after = estimate_context_tokens(state_context)
        logger.info(
            "Deterministic compaction saved ~%d tokens (%d → %d).",
            tokens_before - tokens_after, tokens_before, tokens_after,
        )

        return CompactionResult(
            success=True,
            tokens_before=tokens_before,
            tokens_after=tokens_after,
            alert_level=AlertLevel.OK,
            summary_text=summary_text,
        )

    def _apply_summary_to_state(
        self,
        state_context: Any,
        summary_text: str,
        original_reports: list[Any],
        round_num: int,
    ) -> None:
        """Replace verbose reports with a single compacted summary report."""
        from chemconsensus.models.schemas import (
            RiskLevel, SafetyReport, SafetyIssue,
        )

        # Derive worst risk from originals
        risk_order = {"low": 0, "medium": 1, "high": 2, "critical": 3}
        worst_risk = RiskLevel.LOW
        for r in original_reports:
            r_val = r.overall_risk.value if hasattr(r.overall_risk, "value") else str(r.overall_risk).lower()
            if risk_order.get(r_val, 0) > risk_order.get(
                worst_risk.value if hasattr(worst_risk, "value") else str(worst_risk).lower(), 0
            ):
                worst_risk = r.overall_risk

        is_safe = all(r.is_safe for r in original_reports)

        # Try to parse structured summary from LLM response
        critical_issues: list[SafetyIssue] = []
        try:
            import json
            parsed = json.loads(summary_text)
            for item in parsed.get("critical_issues", []):
                critical_issues.append(SafetyIssue(
                    description=item.get("description", ""),
                    risk_level=RiskLevel.CRITICAL if "critical" in item.get("risk_level", "").lower() else RiskLevel.HIGH,
                    recommendation="See compacted summary for details.",
                    agent_source=item.get("agent", "AutoCompact"),
                ))
            for item in parsed.get("medium_issues", []):
                critical_issues.append(SafetyIssue(
                    description=item.get("description", ""),
                    risk_level=RiskLevel.MEDIUM,
                    recommendation="See compacted summary for details.",
                ))
        except Exception:
            # If JSON parse fails, keep the raw summary — still better than nothing
            critical_issues.append(SafetyIssue(
                description=f"Compacted summary (round {round_num}): {summary_text[:500]}",
                risk_level=worst_risk,
                recommendation="Review compacted summary for details.",
            ))

        compacted_report = SafetyReport(
            agent_name="AutoCompact (LLM)",
            overall_risk=worst_risk,
            issues=critical_issues,
            is_safe=is_safe,
            summary=summary_text[:1000],
            metadata={
                "compacted_from": len(original_reports),
                "round": round_num,
                "method": "llm",
            },
        )

        # Archive into history
        history = getattr(state_context, "history", [])
        if history is None:
            history = []
        history.append({
            "type": "auto_compact",
            "round": round_num,
            "method": "llm",
            "original_report_count": len(original_reports),
        })
        state_context.history = history
        state_context.reports = [compacted_report]
        state_context.combined_report = compacted_report

        # Trim trajectory
        traj = getattr(state_context, "trajectory", []) or []
        if len(traj) > 5:
            state_context.trajectory = traj[-5:]
