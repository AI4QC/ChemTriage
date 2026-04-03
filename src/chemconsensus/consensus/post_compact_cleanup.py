"""Post-Compact Cache Cleanup.

After any compaction event (auto-compact, micro-compact, or manual), this
module systematically invalidates caches and tracking state that may hold
stale references to data that was just compacted away.

Without this cleanup, residual caches can cause:
  - Stale plan hashes triggering false deadlock detection
  - Expired reagent cache entries referencing compacted PubChem data
  - Microcompact state referencing message IDs that no longer exist
  - Diagnostic registry entries for tools that have been compacted out

This module is designed to be called from any compaction path — it is
idempotent and safe to call multiple times.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


def run_post_compact_cleanup(
    state_context: Any,
    *,
    is_full_compact: bool = False,
) -> list[str]:
    """Run cleanup after a compaction event.

    Args:
        state_context: The StateContext that was compacted.
        is_full_compact: True for full auto-compact (Layer 3),
            False for micro-compact (Layer 0-2).

    Returns:
        List of cache names that were cleared.
    """
    cleared: list[str] = []

    # 1. Clear stale plan history hashes (prevent false deadlock after compaction)
    plan_hashes = getattr(state_context, "plan_history_hashes", None)
    if plan_hashes and is_full_compact:
        # Keep only the most recent hash (current plan)
        current_plan = getattr(state_context, "plan", None)
        if current_plan:
            import hashlib
            try:
                plan_str = current_plan.model_dump_json() if hasattr(current_plan, "model_dump_json") else str(current_plan)
                current_hash = hashlib.sha256(plan_str.encode()).hexdigest()
                state_context.plan_history_hashes = {current_hash}
            except Exception:
                state_context.plan_history_hashes = set()
        else:
            state_context.plan_history_hashes = set()
        cleared.append("plan_history_hashes")

    # 2. Clear plan length history (semantic circuit breaker)
    if hasattr(state_context, "plan_length_history") and is_full_compact:
        state_context.plan_length_history = []
        cleared.append("plan_length_history")

    # 3. Trim round digests to last 2 (keep recent context)
    digests = getattr(state_context, "round_digests", [])
    if len(digests) > 2:
        state_context.round_digests = digests[-2:]
        cleared.append("round_digests")

    # 4. Clear diagnostic registry stale entries
    try:
        from chemconsensus.consensus.retry_policy import get_diagnostic_registry
        registry = get_diagnostic_registry()
        if is_full_compact:
            registry.clear()
            cleared.append("diagnostic_registry")
    except Exception:
        pass

    # 5. Clean up task engine terminal tasks
    task_engine = getattr(state_context, "task_engine", None)
    if task_engine is not None:
        try:
            removed = task_engine.cleanup()
            if removed > 0:
                cleared.append(f"task_engine({removed} tasks)")
        except Exception:
            pass

    # 6. Clear linter state (may reference compacted plan data)
    if is_full_compact:
        if hasattr(state_context, "linter_error"):
            state_context.linter_error = None
        if hasattr(state_context, "linter_routing_flags"):
            state_context.linter_routing_flags = []
        cleared.append("linter_state")

    # 7. Reset stall detector state
    try:
        if task_engine and hasattr(task_engine, "_stall_detector"):
            for task_id in list(task_engine._stall_detector._stalled_tasks):
                task_engine._stall_detector.clear(task_id)
            cleared.append("stall_detector")
    except Exception:
        pass

    if cleared:
        logger.info(
            "Post-compact cleanup: cleared %s (full=%s)",
            ", ".join(cleared), is_full_compact,
        )

    return cleared
