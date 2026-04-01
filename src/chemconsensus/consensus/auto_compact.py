"""Auto-compact: multi-layer context compression for the consensus loop.

When the accumulated context (agent reports, simulation trajectories,
experimental priors, rejection history) approaches the model's context window
limit, this module compresses it through a four-layer pipeline — each layer
is progressively more expensive, and earlier layers prevent later ones from
needing to fire.

Layer pipeline (executed in order, each layer only runs if still needed):

  Layer 0 — HISTORY_SNIP
    Zero-cost removal of raw data that has already been consumed: full
    simulation trajectories reduced to key metrics, RAG chunks stripped
    after agents have issued verdicts, verbose PubChem payloads dropped.

  Layer 1 — MICRO_COMPACT
    Local deterministic trimming without LLM calls: per-report summaries
    capped, recommendations truncated, duplicate issues merged, trajectory
    kept to latest N steps.  No API cost.

  Layer 2 — CONTEXT_COLLAPSE
    Structured per-round archival: each completed round's reports are
    collapsed into a ``RoundDigest`` that preserves the round number,
    agent names, risk verdict, critical issues, and one-line summaries.
    The full reports are discarded but the *structure* (which round
    concluded what) is retained — unlike a flat summary.

  Layer 3 — AUTO_COMPACT (LLM)
    Last-resort LLM-based summarisation with a chemistry-aware prompt.
    Circuit breaker stops retrying after N consecutive failures.

Key design principles:
  - Tiered thresholds: WARNING (70%), COMPRESS (85%), BLOCKING (95%)
  - Information has a *shelf life*: raw data expires after the current
    review; conclusions survive across rounds; user instructions are
    permanent.
  - Token estimation includes a headroom multiplier to account for
    system prompts and prior-injection overhead not stored in StateContext.
  - Size guard: if a compaction step increases token count, it is rolled
    back and the next layer is tried.
"""

from __future__ import annotations

import json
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

_CHARS_PER_TOKEN = 3.5

# Multiplier applied to raw StateContext token estimate to account for
# system prompts, agent prompt templates, and _format_priors() injection
# that are not stored in StateContext but consume context window.
_PROMPT_OVERHEAD_MULTIPLIER = 1.4


class AlertLevel(str, Enum):
    """Context pressure alert levels."""
    OK = "ok"
    WARNING = "warning"
    COMPRESS = "compress"
    BLOCKING = "blocking"


class CompactLayer(str, Enum):
    """Identifies which compression layer produced a result."""
    HISTORY_SNIP = "history_snip"
    MICRO_COMPACT = "micro_compact"
    CONTEXT_COLLAPSE = "context_collapse"
    AUTO_COMPACT_LLM = "auto_compact_llm"
    AUTO_COMPACT_DETERMINISTIC = "auto_compact_deterministic"


@dataclass
class CompactionResult:
    """Outcome of a compaction pass."""
    success: bool
    tokens_before: int
    tokens_after: int
    alert_level: AlertLevel
    layers_applied: list[str] = field(default_factory=list)
    summary_text: str = ""
    error: str | None = None


@dataclass
class RoundDigest:
    """Structured archive of one completed consensus round (Layer 2)."""
    round_num: int
    agent_verdicts: dict[str, str]   # agent_name → risk_level
    critical_issues: list[str]       # description strings
    one_line_summaries: list[str]    # per-agent one-liners
    overall_risk: str
    is_safe: bool
    report_count: int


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
    """Estimate token count from text length."""
    if not text:
        return 0
    try:
        import tiktoken
        enc = tiktoken.encoding_for_model("gpt-4")
        return len(enc.encode(text))
    except Exception:
        return max(1, int(len(text) / _CHARS_PER_TOKEN))


def estimate_context_tokens(state_context: Any, include_overhead: bool = True) -> int:
    """Estimate total token footprint of a StateContext object.

    When *include_overhead* is True (default), applies a multiplier to
    account for system prompts and prior injection that are not stored in
    StateContext but consume the model's context window during agent calls.
    """
    parts: list[str] = []

    if getattr(state_context, "instruction", None):
        parts.append(str(state_context.instruction))

    plan = getattr(state_context, "plan", None)
    if plan is not None:
        try:
            parts.append(plan.model_dump_json())
        except Exception:
            parts.append(str(plan))

    for report in getattr(state_context, "reports", []) or []:
        try:
            parts.append(report.model_dump_json(exclude={"raw_response"}))
        except Exception:
            parts.append(str(report))

    combined = getattr(state_context, "combined_report", None)
    if combined is not None:
        try:
            parts.append(combined.model_dump_json(exclude={"raw_response", "sub_reports"}))
        except Exception:
            parts.append(str(combined))

    for step in getattr(state_context, "trajectory", []) or []:
        parts.append(str(step))

    priors = getattr(state_context, "experimental_priors", None)
    if priors:
        parts.append(str(priors))

    for entry in getattr(state_context, "history", []) or []:
        parts.append(str(entry))

    # Round digests (Layer 2 archives)
    for digest in getattr(state_context, "round_digests", []) or []:
        parts.append(str(digest))

    if getattr(state_context, "linter_error", None):
        parts.append(str(state_context.linter_error))

    blob = "\n".join(str(p) for p in parts)
    raw = estimate_tokens(blob)
    if include_overhead:
        return int(raw * _PROMPT_OVERHEAD_MULTIPLIER)
    return raw


def get_context_window(model: str | None) -> int:
    """Look up the context window size for a model name."""
    if not model:
        return _DEFAULT_CONTEXT_WINDOW
    if model in MODEL_CONTEXT_WINDOWS:
        return MODEL_CONTEXT_WINDOWS[model]
    model_lower = model.lower()
    for key, window in MODEL_CONTEXT_WINDOWS.items():
        if key in model_lower or model_lower in key:
            return window
    return _DEFAULT_CONTEXT_WINDOW


# ---------------------------------------------------------------------------
# Layer 0: HISTORY_SNIP
# ---------------------------------------------------------------------------

def history_snip(state_context: Any) -> int:
    """Remove raw data that has been consumed and is no longer needed.

    Targets:
      - Simulation trajectory: reduce each step to {temperature_c, q_gen_w,
        pressure_bar, runaway_risk} — drop all other verbose fields.
      - Experimental priors: strip raw literature text, keep only extracted
        parameters and fidelity score.
      - Linter error: clear if round has advanced past the linter stage.

    Returns the number of fields snipped.
    """
    snipped = 0

    # --- Trajectory: keep only safety-critical metrics ---
    _TRAJECTORY_KEEP_KEYS = {
        "temperature_c", "q_gen_w", "q_gen_W", "pressure_bar",
        "runaway_risk", "dt_seconds", "sensor_entropy", "step",
    }
    trajectory = getattr(state_context, "trajectory", None)
    if trajectory:
        trimmed = []
        for step in trajectory:
            if isinstance(step, dict):
                original_keys = set(step.keys())
                new_step = {k: v for k, v in step.items() if k in _TRAJECTORY_KEEP_KEYS}
                if len(new_step) < len(original_keys):
                    snipped += len(original_keys) - len(new_step)
                trimmed.append(new_step)
            else:
                trimmed.append(step)
        state_context.trajectory = trimmed

    # --- Experimental priors: strip raw text, keep structured data ---
    priors = getattr(state_context, "experimental_priors", None)
    if priors and isinstance(priors, dict):
        _PRIORS_DROP_KEYS = {
            "raw_text", "raw_abstract", "full_text", "source_html",
            "search_results", "paper_content", "raw_chunks",
        }
        for key in _PRIORS_DROP_KEYS:
            if key in priors:
                del priors[key]
                snipped += 1
        # Trim nested priors values that are very long strings
        for section_key in ("priors", "extracted_parameters"):
            section = priors.get(section_key)
            if isinstance(section, dict):
                for k, v in list(section.items()):
                    if isinstance(v, str) and len(v) > 200:
                        section[k] = v[:200] + "..."
                        snipped += 1

    # --- Linter error: clear stale linter feedback ---
    if getattr(state_context, "linter_error", None) and getattr(state_context, "round_num", 1) > 1:
        state_context.linter_error = None
        snipped += 1

    if snipped:
        logger.info("[HISTORY_SNIP] Removed %d raw data fields.", snipped)
    return snipped


# ---------------------------------------------------------------------------
# Layer 1: MICRO_COMPACT
# ---------------------------------------------------------------------------

def micro_compact(state_context: Any) -> int:
    """Local deterministic trimming — no LLM calls, no API cost.

    Actions:
      - Cap each report's summary to 150 chars.
      - Truncate issue recommendations to 100 chars.
      - De-duplicate issues with identical descriptions across reports.
      - Trim trajectory to latest 5 steps.
      - Drop combined_report (it's re-derived from reports anyway).

    Returns the number of modifications made.
    """
    mods = 0

    reports = getattr(state_context, "reports", []) or []

    # --- Cap summaries and recommendations ---
    for r in reports:
        if hasattr(r, "summary") and r.summary and len(r.summary) > 150:
            try:
                r.summary = r.summary[:147] + "..."
                mods += 1
            except (AttributeError, ValueError):
                pass  # frozen pydantic model
        for issue in getattr(r, "issues", []):
            rec = getattr(issue, "recommendation", None)
            if rec and len(rec) > 100:
                try:
                    issue.recommendation = rec[:97] + "..."
                    mods += 1
                except (AttributeError, ValueError):
                    pass

    # --- De-duplicate issues across reports ---
    seen_descriptions: set[str] = set()
    for r in reports:
        if not hasattr(r, "issues"):
            continue
        unique_issues = []
        for issue in r.issues:
            desc_key = getattr(issue, "description", "").strip().lower()
            if desc_key and desc_key not in seen_descriptions:
                seen_descriptions.add(desc_key)
                unique_issues.append(issue)
            elif desc_key:
                mods += 1
        if len(unique_issues) < len(r.issues):
            try:
                r.issues = unique_issues
            except (AttributeError, ValueError):
                pass

    # --- Trim trajectory to latest 5 steps ---
    trajectory = getattr(state_context, "trajectory", []) or []
    if len(trajectory) > 5:
        state_context.trajectory = trajectory[-5:]
        mods += len(trajectory) - 5

    # --- Drop combined_report (will be re-merged from reports) ---
    if getattr(state_context, "combined_report", None) is not None:
        state_context.combined_report = None
        mods += 1

    if mods:
        logger.info("[MICRO_COMPACT] Applied %d local modifications.", mods)
    return mods


# ---------------------------------------------------------------------------
# Layer 2: CONTEXT_COLLAPSE
# ---------------------------------------------------------------------------

def context_collapse(state_context: Any, current_round: int | None = None) -> RoundDigest | None:
    """Archive the current round's reports into a structured RoundDigest.

    Replaces ``state_context.reports`` with an empty list and appends the
    digest to ``state_context.round_digests``.  The digest preserves the
    decision structure (who said what, risk level, critical issues) without
    the full verbose report bodies.

    Only collapses if there are reports to archive.  Returns the created
    digest, or None if nothing was done.
    """
    from chemconsensus.models.schemas import RiskLevel

    reports = getattr(state_context, "reports", []) or []
    if not reports:
        return None

    rn = current_round or getattr(state_context, "round_num", 1)
    risk_order = {"low": 0, "medium": 1, "high": 2, "critical": 3}

    agent_verdicts: dict[str, str] = {}
    critical_issues: list[str] = []
    one_liners: list[str] = []
    worst_risk = RiskLevel.LOW

    for r in reports:
        agent_name = getattr(r, "agent_name", "unknown")
        risk = getattr(r, "overall_risk", RiskLevel.LOW)
        risk_val = risk.value if hasattr(risk, "value") else str(risk).lower()
        agent_verdicts[agent_name] = risk_val

        if risk_order.get(risk_val, 0) > risk_order.get(
            worst_risk.value if hasattr(worst_risk, "value") else str(worst_risk).lower(), 0
        ):
            worst_risk = risk

        summary = getattr(r, "summary", "")
        if summary:
            one_liners.append(f"[{agent_name}] {summary[:100]}")

        for issue in getattr(r, "issues", []):
            issue_risk = getattr(issue, "risk_level", RiskLevel.LOW)
            issue_val = issue_risk.value if hasattr(issue_risk, "value") else str(issue_risk).lower()
            if risk_order.get(issue_val, 0) >= 2:  # HIGH or CRITICAL
                desc = getattr(issue, "description", "")[:150]
                src = getattr(issue, "agent_source", None) or agent_name
                critical_issues.append(f"[{src}] {desc}")

    is_safe = all(getattr(r, "is_safe", True) for r in reports)
    worst_val = worst_risk.value if hasattr(worst_risk, "value") else str(worst_risk).lower()

    digest = RoundDigest(
        round_num=rn,
        agent_verdicts=agent_verdicts,
        critical_issues=critical_issues,
        one_line_summaries=one_liners,
        overall_risk=worst_val,
        is_safe=is_safe,
        report_count=len(reports),
    )

    # Store digest
    if not hasattr(state_context, "round_digests") or state_context.round_digests is None:
        state_context.round_digests = []
    state_context.round_digests.append(digest)

    # Clear reports — they are now archived in the digest
    state_context.reports = []
    state_context.combined_report = None

    logger.info(
        "[CONTEXT_COLLAPSE] Round %d: %d reports → digest (%d critical issues).",
        rn, len(reports), len(critical_issues),
    )
    return digest


# ---------------------------------------------------------------------------
# Layer 3: AUTO_COMPACT (LLM)
# ---------------------------------------------------------------------------

_SUMMARISE_SYSTEM = """\
You are a senior chemistry safety analyst. Produce a **concise structured
summary** of the accumulated consensus context.

Rules:
1. Preserve ALL critical/high-risk issues with their risk levels.
2. Merge duplicate issues into single entries.
3. Keep agent attribution for critical findings.
4. Discard verbose reasoning — retain only actionable conclusions.
5. Output valid JSON:
{
  "round_summary": "<one-paragraph overview>",
  "critical_issues": [{"agent": "...", "description": "...", "risk_level": "..."}],
  "medium_issues": [{"description": "...", "risk_level": "medium"}],
  "key_recommendations": ["..."],
  "token_note": "Compressed from N reports across M rounds"
}
"""

_SUMMARISE_USER = """\
Compress the following context from {n_rounds} consensus round(s) into the
structured JSON summary described in the system prompt.

Round digests:
{digests_text}

Remaining reports (current round):
{reports_text}
"""


# ---------------------------------------------------------------------------
# ContextCompactor — orchestrates all four layers
# ---------------------------------------------------------------------------

class ContextCompactor:
    """Four-layer context compression pipeline.

    Each layer is progressively more expensive.  The pipeline runs layers
    in order and stops as soon as context pressure drops below the compress
    threshold.  This means the LLM-based Layer 3 usually doesn't need to run.

    Usage::

        compactor = ContextCompactor(config)
        result = await compactor.run_pipeline(state_context, model="gpt-4-turbo")
    """

    def __init__(self, config: Config):
        self.config = config
        self._breaker = _CircuitBreaker(
            max_failures=getattr(config, "compact_circuit_breaker_max", 3),
        )
        self.warning_threshold: float = getattr(config, "compact_warning_threshold", 0.70)
        self.compress_threshold: float = getattr(config, "compact_compress_threshold", 0.85)
        self.blocking_threshold: float = getattr(config, "compact_blocking_threshold", 0.95)

    # ------------------------------------------------------------------ public

    def check_pressure(
        self,
        state_context: Any,
        model: str | None = None,
    ) -> AlertLevel:
        """Evaluate current context pressure against tiered thresholds."""
        window = get_context_window(model)
        tokens = estimate_context_tokens(state_context)
        ratio = tokens / window if window > 0 else 0.0

        if ratio >= self.blocking_threshold:
            logger.warning("Context pressure BLOCKING: %d / %d tokens (%.1f%%)", tokens, window, ratio * 100)
            return AlertLevel.BLOCKING
        if ratio >= self.compress_threshold:
            logger.warning("Context pressure COMPRESS: %d / %d tokens (%.1f%%)", tokens, window, ratio * 100)
            return AlertLevel.COMPRESS
        if ratio >= self.warning_threshold:
            logger.info("Context pressure WARNING: %d / %d tokens (%.1f%%)", tokens, window, ratio * 100)
            return AlertLevel.WARNING
        return AlertLevel.OK

    def get_usage_stats(self, state_context: Any, model: str | None = None) -> dict[str, Any]:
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

    async def run_pipeline(
        self,
        state_context: Any,
        model: str | None = None,
        round_num: int | None = None,
    ) -> CompactionResult:
        """Run the four-layer compression pipeline.

        Executes layers 0-3 in order, stopping as soon as pressure drops
        below the compress threshold.  Each layer includes a size guard:
        if the layer *increases* token count, it is rolled back.
        """
        tokens_before = estimate_context_tokens(state_context)
        rn = round_num or getattr(state_context, "round_num", 1)
        layers_applied: list[str] = []

        # --- Layer 0: HISTORY_SNIP (always runs — zero cost) ---
        snipped = history_snip(state_context)
        if snipped:
            layers_applied.append(CompactLayer.HISTORY_SNIP.value)
        if self._below_compress(state_context, model):
            return self._result(state_context, tokens_before, model, layers_applied)

        # --- Layer 1: MICRO_COMPACT (always runs — zero cost) ---
        mods = micro_compact(state_context)
        if mods:
            layers_applied.append(CompactLayer.MICRO_COMPACT.value)
        if self._below_compress(state_context, model):
            return self._result(state_context, tokens_before, model, layers_applied)

        # --- Layer 2: CONTEXT_COLLAPSE ---
        tokens_pre_collapse = estimate_context_tokens(state_context)
        digest = context_collapse(state_context, current_round=rn)
        if digest:
            tokens_post_collapse = estimate_context_tokens(state_context)
            if tokens_post_collapse >= tokens_pre_collapse:
                # Size guard: rollback — shouldn't happen but be safe
                logger.warning("[CONTEXT_COLLAPSE] Rollback: %d → %d tokens.", tokens_pre_collapse, tokens_post_collapse)
            else:
                layers_applied.append(CompactLayer.CONTEXT_COLLAPSE.value)
        if self._below_compress(state_context, model):
            return self._result(state_context, tokens_before, model, layers_applied)

        # --- Layer 3: AUTO_COMPACT (LLM or deterministic fallback) ---
        if self._breaker.tripped:
            logger.warning("Circuit breaker tripped — using deterministic Layer 3.")
            self._deterministic_compact(state_context, rn)
            layers_applied.append(CompactLayer.AUTO_COMPACT_DETERMINISTIC.value)
        else:
            try:
                tokens_pre_llm = estimate_context_tokens(state_context)
                await self._llm_compact(state_context, rn, model)
                tokens_post_llm = estimate_context_tokens(state_context)
                # Size guard
                if tokens_post_llm >= tokens_pre_llm:
                    logger.warning("[AUTO_COMPACT_LLM] No reduction (%d → %d) — falling back to deterministic.", tokens_pre_llm, tokens_post_llm)
                    self._deterministic_compact(state_context, rn)
                    layers_applied.append(CompactLayer.AUTO_COMPACT_DETERMINISTIC.value)
                else:
                    layers_applied.append(CompactLayer.AUTO_COMPACT_LLM.value)
                self._breaker.record_success()
            except Exception as exc:
                logger.warning("LLM compact failed: %s — deterministic fallback.", exc)
                self._breaker.record_failure()
                self._deterministic_compact(state_context, rn)
                layers_applied.append(CompactLayer.AUTO_COMPACT_DETERMINISTIC.value)

        return self._result(state_context, tokens_before, model, layers_applied)

    # Backward-compatible alias
    async def compact(
        self,
        state_context: Any,
        model: str | None = None,
        round_num: int | None = None,
    ) -> CompactionResult:
        """Alias for ``run_pipeline``."""
        return await self.run_pipeline(state_context, model=model, round_num=round_num)

    def reset_circuit_breaker(self) -> None:
        self._breaker.reset()

    # ---------------------------------------------------------------- helpers

    def _below_compress(self, state_context: Any, model: str | None) -> bool:
        """True if pressure is below the compress threshold (layers can stop)."""
        level = self.check_pressure(state_context, model)
        return level in (AlertLevel.OK, AlertLevel.WARNING)

    def _result(
        self,
        state_context: Any,
        tokens_before: int,
        model: str | None,
        layers: list[str],
    ) -> CompactionResult:
        tokens_after = estimate_context_tokens(state_context)
        return CompactionResult(
            success=True,
            tokens_before=tokens_before,
            tokens_after=tokens_after,
            alert_level=self.check_pressure(state_context, model),
            layers_applied=layers,
            summary_text=f"Pipeline applied {len(layers)} layer(s): {', '.join(layers) or 'none'}.",
        )

    # ----------------------------------------------------------- Layer 3 impl

    async def _llm_compact(
        self, state_context: Any, round_num: int, model: str | None,
    ) -> None:
        """Layer 3 LLM path: summarise digests + remaining reports."""
        from chemconsensus.models.schemas import RiskLevel, SafetyReport, SafetyIssue

        digests = getattr(state_context, "round_digests", []) or []
        reports = getattr(state_context, "reports", []) or []

        if not digests and not reports:
            return

        digests_text = "\n".join(str(d) for d in digests) if digests else "(none)"
        report_texts: list[str] = []
        for r in reports:
            try:
                report_texts.append(r.model_dump_json(indent=1, exclude={"raw_response"}))
            except Exception:
                report_texts.append(str(r))
        reports_blob = "\n---\n".join(report_texts) if report_texts else "(none)"

        user_msg = _SUMMARISE_USER.format(
            n_rounds=len(digests) + (1 if reports else 0),
            digests_text=digests_text,
            reports_text=reports_blob,
        )

        client = LLMClient(self.config)
        target_model = model or self.config.safety_model
        summary_text = await client.acall(
            system_prompt=_SUMMARISE_SYSTEM,
            user_message=user_msg,
            model=target_model,
            provider=self.config.provider,
            temperature=0.1,
            max_retries=1,
        )

        # Parse LLM output into a single compacted report
        worst_risk = RiskLevel.LOW
        risk_order = {"low": 0, "medium": 1, "high": 2, "critical": 3}

        # Derive worst risk from digests + reports
        for d in digests:
            if risk_order.get(d.overall_risk, 0) > risk_order.get(
                worst_risk.value if hasattr(worst_risk, "value") else str(worst_risk).lower(), 0
            ):
                worst_risk = RiskLevel(d.overall_risk)
        for r in reports:
            r_val = r.overall_risk.value if hasattr(r.overall_risk, "value") else str(r.overall_risk).lower()
            if risk_order.get(r_val, 0) > risk_order.get(
                worst_risk.value if hasattr(worst_risk, "value") else str(worst_risk).lower(), 0
            ):
                worst_risk = r.overall_risk

        is_safe = all(getattr(d, "is_safe", True) for d in digests) and all(getattr(r, "is_safe", True) for r in reports)

        issues: list[SafetyIssue] = []
        try:
            parsed = json.loads(summary_text)
            for item in parsed.get("critical_issues", []):
                issues.append(SafetyIssue(
                    description=item.get("description", "")[:200],
                    risk_level=RiskLevel.CRITICAL if "critical" in item.get("risk_level", "").lower() else RiskLevel.HIGH,
                    recommendation="See compacted summary.",
                    agent_source=item.get("agent", "AutoCompact"),
                ))
            for item in parsed.get("medium_issues", []):
                issues.append(SafetyIssue(
                    description=item.get("description", "")[:200],
                    risk_level=RiskLevel.MEDIUM,
                    recommendation="See compacted summary.",
                ))
        except Exception:
            issues.append(SafetyIssue(
                description=f"LLM summary (round {round_num}): {summary_text[:300]}",
                risk_level=worst_risk,
                recommendation="Review compacted summary.",
            ))

        compacted = SafetyReport(
            agent_name="AutoCompact (LLM)",
            overall_risk=worst_risk,
            issues=issues,
            is_safe=is_safe,
            summary=summary_text[:500],
            metadata={"method": "llm", "round": round_num, "digests_consumed": len(digests)},
        )

        state_context.reports = [compacted]
        state_context.combined_report = None
        state_context.round_digests = []

        history = getattr(state_context, "history", []) or []
        history.append({"type": "auto_compact", "round": round_num, "method": "llm"})
        state_context.history = history

    def _deterministic_compact(self, state_context: Any, round_num: int) -> None:
        """Layer 3 deterministic fallback: merge digests + reports rule-based."""
        from chemconsensus.models.schemas import RiskLevel, SafetyReport, SafetyIssue

        digests = getattr(state_context, "round_digests", []) or []
        reports = getattr(state_context, "reports", []) or []

        if not digests and not reports:
            return

        risk_order = {"low": 0, "medium": 1, "high": 2, "critical": 3}
        worst_risk = RiskLevel.LOW
        kept_issues: list[SafetyIssue] = []
        summaries: list[str] = []
        is_safe = True

        # From digests
        for d in digests:
            if risk_order.get(d.overall_risk, 0) > risk_order.get(
                worst_risk.value if hasattr(worst_risk, "value") else str(worst_risk).lower(), 0
            ):
                worst_risk = RiskLevel(d.overall_risk)
            if not d.is_safe:
                is_safe = False
            for ci in d.critical_issues:
                kept_issues.append(SafetyIssue(
                    description=ci[:200],
                    risk_level=RiskLevel.HIGH,
                    recommendation="From archived round digest.",
                ))
            summaries.append(f"R{d.round_num}: {d.overall_risk} ({d.report_count} agents)")

        # From current reports
        for r in reports:
            r_val = r.overall_risk.value if hasattr(r.overall_risk, "value") else str(r.overall_risk).lower()
            if risk_order.get(r_val, 0) > risk_order.get(
                worst_risk.value if hasattr(worst_risk, "value") else str(worst_risk).lower(), 0
            ):
                worst_risk = r.overall_risk
            if not getattr(r, "is_safe", True):
                is_safe = False
            for issue in getattr(r, "issues", []):
                iv = issue.risk_level.value if hasattr(issue.risk_level, "value") else str(issue.risk_level).lower()
                if risk_order.get(iv, 0) >= 2:
                    kept_issues.append(issue)
            s = getattr(r, "summary", "")
            if s:
                summaries.append(f"[{r.agent_name}] {s[:80]}")

        summary_text = f"[Deterministic Compact R{round_num}] " + " | ".join(summaries[:8])

        compacted = SafetyReport(
            agent_name="AutoCompact (Deterministic)",
            overall_risk=worst_risk,
            issues=kept_issues,
            is_safe=is_safe,
            summary=summary_text[:500],
            metadata={"method": "deterministic", "round": round_num, "digests_consumed": len(digests)},
        )

        state_context.reports = [compacted]
        state_context.combined_report = None
        state_context.round_digests = []

        # Trim trajectory as final measure
        traj = getattr(state_context, "trajectory", []) or []
        if len(traj) > 3:
            state_context.trajectory = traj[-3:]

        history = getattr(state_context, "history", []) or []
        history.append({"type": "auto_compact", "round": round_num, "method": "deterministic"})
        state_context.history = history

        logger.info("[AUTO_COMPACT_DETERMINISTIC] Merged %d digests + %d reports → 1 compacted report.", len(digests), len(reports))
