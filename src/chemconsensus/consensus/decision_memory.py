"""Decision Memory Cache — auto-extract and reuse committee conclusions.

This module implements a persistent caching mechanism for committee decisions, 
allowing the system to bypass redundant inference for recurring synthesis plans.

Architecture
============

Two-level keying — both stored on every cache entry so that lookups can
be served from either path:

1. **Instruction key** — ``SHA-256(instruction_text ‖ full environment ‖
   decision configuration)``.  Catches exact-duplicate natural-language
   requests under the same review conditions.  This is checked first in
   ``arun()`` (the most common entry point).

2. **Plan key** — ``SHA-256(full structured plan ‖ full environment ‖
   decision configuration)``.  This is checked in ``evaluate_plan()`` and
   when the instruction is already a SynthesisPlan.

Safety guardrails
-----------------
- Every supported plan and environment field that can affect a review is part
  of the key. Credentials are excluded.
- Only ``APPROVE`` / ``REJECT`` are cached.  ``ESCALATE`` and
  ``ACTIVE_PROBE`` are never cached — they indicate uncertainty that must
  be re-evaluated.
- TTL enforcement (default 30 days); entries older than this are never
  served.
- A per-session cursor set prevents double-extraction within one run.

Concurrency
-----------
- Writes are serialised via an ``asyncio.Lock``.
- An in-memory index (lazy-loaded, double-checked-locking) gives O(1)
  lookups after the initial cold scan.
- Background save tasks are tracked so ``drain()`` can await them on
  shutdown — prevents the silent loss that plain ``create_task`` suffers
  from.

Zero-dependency design
----------------------
Uses only stdlib (hashlib · json · pathlib · asyncio).  Works offline,
in air-gapped labs, and in Docker without Redis/SQLite.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from dataclasses import dataclass, field, fields, is_dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from chemconsensus.models.schemas import (
        ConsensusDecision,
        ConsensusResult,
        EnvironmentContext,
        SynthesisPlan,
    )

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_DEFAULT_MEMORY_DIR = Path("memory") / "decisions"
_DEFAULT_TTL_DAYS = 30
_CACHE_KEY_VERSION = 4
# Only cache terminal decisions — ESCALATE / ACTIVE_PROBE carry too much
# uncertainty to replay safely.
_CACHEABLE_DECISIONS = {"approve", "reject"}

# These values either contain credentials or control cache persistence and
# observability rather than the committee decision itself.
_CONFIG_CACHE_IGNORED_FIELDS = {
    "api_key",
    "cost_tracking_enabled",
    "cost_tracking_file",
    "database_url",
    "decision_memory_dir",
    "decision_memory_enabled",
    "decision_memory_ttl_days",
    "live_dashboard_enabled",
    "agent_summariser_enabled",
    "agent_summariser_interval_s",
    "memory_extraction_enabled",
    "magic_docs_enabled",
    "pushplus_token",
    "pushplus_url",
    "wechat_webhook_url",
    "wecom_agentid",
    "wecom_corpid",
    "wecom_corpsecret",
    "wecom_push_url",
    "wecom_token_url",
}
_SENSITIVE_NAME_PARTS = ("credential", "password", "secret", "token", "webhook")


# ---------------------------------------------------------------------------
# Data model  (schema version 4)
# ---------------------------------------------------------------------------


@dataclass
class DecisionMemory:
    """A single cached committee decision record.

    Stored as one JSON object per line in a monthly JSONL file.
    Schema version 4 stores the full observable result and the exact context
    needed for targeted invalidation. Older entries still parse, but their
    keys cannot match v4 lookups.
    """

    key: str
    """Plan-level cache key (SHA-256 hex digest)."""

    instruction_key: str
    """Instruction-level cache key (SHA-256 hex, empty when the caller
    passed a structured SynthesisPlan instead of a string)."""

    decision: str
    """ConsensusDecision value string (e.g. 'approve', 'reject')."""

    is_safe: bool
    """Whether the plan was considered safe (derived from decision)."""

    arbiter_reasoning: str
    """Short arbiter reasoning (first 1 000 chars to keep files lean)."""

    safety_issues_summary: list[dict[str, str]]
    """Distilled list of {description, risk_level, agent, recommendation}."""

    plan_title: str
    """Original plan title for human audit / grep."""

    reagent_names: list[str]
    """Sorted reagent names used to generate the key."""

    reagent_quantities: list[str]
    """Sorted ``name:quantity`` tokens that form the plan-level key.  Added
    in schema v2 to make the key quantity-sensitive."""

    safety_tier: str
    """Safety tier used (e.g. 'industrial', 'academic')."""

    overall_confidence: float
    """Aggregate confidence score at time of caching."""

    rounds_taken: int
    """Number of debate rounds."""

    objective: str = ""
    """Plan objective retained for targeted manual invalidation."""

    result_payload: dict[str, Any] = field(default_factory=dict)
    """Complete JSON-safe ConsensusResult payload returned on a cache hit."""

    namespace: str = ""
    """Decision-configuration namespace used to build the cache key."""

    environment_payload: dict[str, Any] = field(default_factory=dict)
    """Exact environment payload used by targeted invalidation."""

    created_at: float = field(default_factory=time.time)
    """Unix timestamp when this entry was written."""

    version: int = _CACHE_KEY_VERSION
    """Schema version for forward-compatible migration."""

    # -- helpers -----------------------------------------------------------

    def is_expired(self, ttl_days: int = _DEFAULT_TTL_DAYS) -> bool:
        return (time.time() - self.created_at) > ttl_days * 86_400

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "instruction_key": self.instruction_key,
            "decision": self.decision,
            "is_safe": self.is_safe,
            "arbiter_reasoning": self.arbiter_reasoning,
            "safety_issues_summary": self.safety_issues_summary,
            "plan_title": self.plan_title,
            "reagent_names": self.reagent_names,
            "reagent_quantities": self.reagent_quantities,
            "safety_tier": self.safety_tier,
            "overall_confidence": self.overall_confidence,
            "rounds_taken": self.rounds_taken,
            "objective": self.objective,
            "result_payload": self.result_payload,
            "namespace": self.namespace,
            "environment_payload": self.environment_payload,
            "created_at": self.created_at,
            "version": self.version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DecisionMemory":
        """Deserialise, gracefully handling v1 entries that lack new fields."""
        return cls(
            key=data["key"],
            instruction_key=data.get("instruction_key", ""),
            decision=data["decision"],
            is_safe=data.get("is_safe", data["decision"] == "approve"),
            arbiter_reasoning=data.get("arbiter_reasoning", ""),
            safety_issues_summary=data.get("safety_issues_summary", []),
            plan_title=data.get("plan_title", ""),
            reagent_names=data.get("reagent_names", []),
            reagent_quantities=data.get("reagent_quantities", []),
            safety_tier=data.get("safety_tier", "industrial"),
            overall_confidence=data.get("overall_confidence", 1.0),
            rounds_taken=data.get("rounds_taken", 0),
            objective=data.get("objective", ""),
            result_payload=data.get("result_payload", {}),
            namespace=data.get("namespace", ""),
            environment_payload=data.get("environment_payload", {}),
            created_at=data.get("created_at", 0.0),
            version=data.get("version", 1),
        )


# ---------------------------------------------------------------------------
# Cache engine
# ---------------------------------------------------------------------------


def _tier_str(environment: "EnvironmentContext") -> str:
    """Normalise the safety tier to a plain string."""
    tier = getattr(environment, "safety_tier", "industrial")
    return tier.value if hasattr(tier, "value") else str(tier)


def _is_sensitive_name(name: str) -> bool:
    lowered = name.lower()
    return lowered == "api_key" or any(part in lowered for part in _SENSITIVE_NAME_PARTS)


def _cache_json_value(value: Any) -> Any:
    """Convert supported configuration values to deterministic JSON data."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Path):
        return str(value)
    if hasattr(value, "model_dump"):
        return _cache_json_value(value.model_dump(mode="python"))
    if is_dataclass(value) and not isinstance(value, type):
        return {
            item.name: _cache_json_value(getattr(value, item.name))
            for item in fields(value)
            if item.name not in _CONFIG_CACHE_IGNORED_FIELDS
            and not _is_sensitive_name(item.name)
        }
    if isinstance(value, dict):
        return {
            str(key): _cache_json_value(item)
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
            if str(key) not in _CONFIG_CACHE_IGNORED_FIELDS
            and not _is_sensitive_name(str(key))
        }
    if isinstance(value, (list, tuple)):
        return [_cache_json_value(item) for item in value]
    if isinstance(value, (set, frozenset)):
        converted = [_cache_json_value(item) for item in value]
        return sorted(
            converted,
            key=lambda item: json.dumps(item, sort_keys=True, ensure_ascii=False),
        )
    if isinstance(value, SimpleNamespace):
        return _cache_json_value(vars(value))
    return str(value)


def _stable_cache_key(kind: str, payload: Any, namespace: str = "") -> str:
    raw = json.dumps(
        {
            "version": _CACHE_KEY_VERSION,
            "kind": kind,
            "namespace": namespace,
            "payload": payload,
        },
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def cache_namespace_from_config(config: Any) -> str:
    """Return the decision-relevant configuration namespace for cache keys.

    The digest changes when model, prompt, physics, routing, or experiment
    settings change.  Credentials and persistence/observability settings are
    intentionally omitted.
    """
    return _stable_cache_key("configuration", _cache_json_value(config))


def _environment_cache_payload(environment: "EnvironmentContext") -> dict[str, Any]:
    payload = environment.model_dump(mode="json", exclude={"credential_token"})
    for field_name in ("vision_video_path", "vision_audio_path", "raw_video_path"):
        raw_path = payload.get(field_name)
        if not raw_path:
            continue
        digest = hashlib.sha256()
        try:
            with Path(raw_path).open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            content_sha256: str | None = digest.hexdigest()
        except OSError:
            content_sha256 = None
        payload[field_name] = {
            "path": raw_path,
            "content_sha256": content_sha256,
        }
    # These orchestration fields are intentionally excluded from model prompts,
    # but they still change which workflow performs the review.
    payload["workflow_mode"] = getattr(environment, "workflow_mode", None)
    payload["dataset_category"] = getattr(environment, "dataset_category", None)
    payload["internal_routing_tags"] = sorted(
        getattr(environment, "internal_routing_tags", []) or []
    )
    return payload


def _plan_cache_payload(plan: "SynthesisPlan") -> dict[str, Any]:
    # Arbiter and calibration prompts serialise the complete plan, including
    # reasoning/raw_response, so the cache key must see those same inputs.
    return plan.model_dump(mode="json")


class DecisionMemoryCache:
    """Reads and writes decision memories; provides two-level cache lookup.

    Thread / task safety
    --------------------
    - Writes are serialised via an ``asyncio.Lock`` — no interleaved JSONL.
    - An in-memory index is built lazily (double-checked locking) so the
      first lookup pays a cold-scan cost and subsequent lookups are O(1).
    - Background save tasks are tracked so ``drain()`` can await them
      before shutdown.

    Usage
    -----
    ::

        cache = DecisionMemoryCache()

        # Instruction-level lookup (most common — arun receives a string)
        cached = await cache.lookup_by_instruction("synthesise aspirin", env)
        if cached:
            return cached

        # Plan-level lookup (evaluate_plan receives a SynthesisPlan)
        cached = await cache.lookup(plan, env)
        if cached:
            return cached

        # … run full committee …

        # Fire-and-forget save (background task, tracked for drain)
        cache.schedule_save(plan, env, result, instruction_text="synthesise aspirin")
    """

    def __init__(
        self,
        memory_dir: Path | str | None = None,
        ttl_days: int = _DEFAULT_TTL_DAYS,
        enabled: bool = True,
        namespace: str = "",
    ) -> None:
        self.memory_dir = Path(memory_dir or _DEFAULT_MEMORY_DIR)
        self.ttl_days = ttl_days
        self.enabled = enabled
        self.namespace = namespace

        # asyncio.Lock — serialises both writes and the initial index build
        self._lock = asyncio.Lock()

        # Lazy in-memory index: key → DecisionMemory.
        # Both plan keys and instruction keys point into this dict.
        self._index: dict[str, DecisionMemory] | None = None

        # Per-session guard: keys already saved this session.
        self._saved_this_session: set[tuple[str, str]] = set()

        # Tracked background tasks for drain().
        self._pending_tasks: set[asyncio.Task[None]] = set()

    # ==================================================================
    # Key computation
    # ==================================================================

    @staticmethod
    def plan_cache_key(
        plan: "SynthesisPlan",
        environment: "EnvironmentContext",
        namespace: str = "",
    ) -> str:
        """Plan-level key for all supported structured review inputs."""
        return _stable_cache_key(
            "plan",
            {
                "plan": _plan_cache_payload(plan),
                "environment": _environment_cache_payload(environment),
            },
            namespace,
        )

    @staticmethod
    def instruction_cache_key(
        instruction: str,
        environment: "EnvironmentContext",
        namespace: str = "",
    ) -> str:
        """Instruction-level key for text plus supported review inputs."""
        return _stable_cache_key(
            "instruction",
            {
                "instruction": instruction,
                "environment": _environment_cache_payload(environment),
            },
            namespace,
        )

    # Backward-compatible alias — tests / external callers that used the old
    # single-key ``cache_key`` keep working.
    def cache_key(
        self,
        plan: "SynthesisPlan",
        environment: "EnvironmentContext",
    ) -> str:  # pragma: no cover
        return self.plan_cache_key(plan, environment, self.namespace)

    # ==================================================================
    # In-memory index  (lazy, double-checked locking)
    # ==================================================================

    async def _ensure_index(self) -> dict[str, DecisionMemory]:
        """Return the in-memory index, building it on first access."""
        if self._index is not None:
            return self._index
        async with self._lock:
            if self._index is not None:          # double-check
                return self._index
            self._index = await asyncio.to_thread(self._build_index)
            return self._index

    def _build_index(self) -> dict[str, DecisionMemory]:
        """Scan all JSONL files and build key → entry mapping."""
        idx: dict[str, DecisionMemory] = {}
        for path in self._all_jsonl_files():
            try:
                with path.open("r", encoding="utf-8") as fh:
                    for line in fh:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            entry = DecisionMemory.from_dict(json.loads(line))
                        except Exception:
                            continue
                        # Index under all keys the entry carries.
                        idx[entry.key] = entry
                        if entry.instruction_key:
                            idx[entry.instruction_key] = entry
            except OSError:
                continue
        return idx

    # ==================================================================
    # Public lookup API
    # ==================================================================

    async def lookup(
        self,
        plan: "SynthesisPlan",
        environment: "EnvironmentContext",
    ) -> "ConsensusResult | None":
        """Plan-level lookup.  Returns ``None`` on miss / expiry / error."""
        if not self.enabled:
            return None
        key = self.plan_cache_key(plan, environment, self.namespace)
        return await self._lookup_by_key(key)

    async def lookup_by_instruction(
        self,
        instruction: str,
        environment: "EnvironmentContext",
    ) -> "ConsensusResult | None":
        """Instruction-level lookup.  Returns ``None`` on miss / expiry / error."""
        if not self.enabled:
            return None
        key = self.instruction_cache_key(instruction, environment, self.namespace)
        return await self._lookup_by_key(key)

    async def _lookup_by_key(self, key: str) -> "ConsensusResult | None":
        """Low-level lookup shared by both plan and instruction paths."""
        try:
            index = await self._ensure_index()
            entry = index.get(key)
            if entry is None:
                logger.debug("[DecisionCache] MISS key=%s…", key[:12])
                return None
            if entry.is_expired(self.ttl_days):
                logger.info(
                    "[DecisionCache] EXPIRED key=%s… (age > %d days)",
                    key[:12], self.ttl_days,
                )
                return None
            logger.info(
                "[DecisionCache] HIT key=%s… decision=%s plan=%r",
                key[:12], entry.decision, entry.plan_title,
            )
            return self._reconstruct_result(entry)
        except Exception as exc:
            logger.warning("[DecisionCache] lookup error: %s", exc)
            return None

    # ==================================================================
    # Public save API
    # ==================================================================

    async def extract_and_save(
        self,
        plan: "SynthesisPlan",
        environment: "EnvironmentContext",
        result: "ConsensusResult",
        *,
        instruction_text: str | None = None,
    ) -> None:
        """Persist a decision to disk.

        Guards:
          - Skips ``ESCALATE`` / ``ACTIVE_PROBE`` (not cacheable).
          - Skips if already saved this session (cursor guard).
          - Skips if disabled.

        Parameters
        ----------
        instruction_text:
            The original natural-language instruction.  When provided, an
            instruction-level key is computed and stored alongside the
            plan key so that future string-based lookups hit the cache.
        """
        if not self.enabled:
            return

        decision_str = (
            result.decision.value
            if hasattr(result.decision, "value")
            else str(result.decision)
        ).lower()

        if decision_str not in _CACHEABLE_DECISIONS:
            logger.debug(
                "[DecisionCache] skip — decision=%s not cacheable", decision_str,
            )
            return

        plan_key = self.plan_cache_key(plan, environment, self.namespace)
        instr_key = (
            self.instruction_cache_key(
                instruction_text, environment, self.namespace,
            )
            if instruction_text
            else ""
        )

        try:
            entry = self._build_entry(
                plan_key,
                instr_key,
                plan,
                environment,
                result,
                namespace=self.namespace,
            )
            save_key = (plan_key, instr_key)
            async with self._lock:
                if save_key in self._saved_this_session:
                    logger.debug(
                        "[DecisionCache] skip — already saved key=%s… this session",
                        plan_key[:12],
                    )
                    return
                await asyncio.to_thread(self._append_entry, entry)
                # Update in-memory index immediately.
                idx = self._index
                if idx is not None:
                    idx[entry.key] = entry
                    if entry.instruction_key:
                        idx[entry.instruction_key] = entry
                self._saved_this_session.add(save_key)

            logger.info(
                "[DecisionCache] saved decision=%s key=%s… plan=%r",
                decision_str, plan_key[:12], entry.plan_title,
            )
        except Exception as exc:
            logger.warning("[DecisionCache] extract_and_save error: %s", exc)

    def schedule_save(
        self,
        plan: "SynthesisPlan",
        environment: "EnvironmentContext",
        result: "ConsensusResult",
        *,
        instruction_text: str | None = None,
    ) -> None:
        """Fire-and-forget wrapper: creates a tracked background task.

        Unlike a bare ``asyncio.create_task``, the task is tracked in
        ``_pending_tasks`` so ``drain()`` can await it before shutdown.
        """
        task = asyncio.create_task(
            self.extract_and_save(
                plan, environment, result,
                instruction_text=instruction_text,
            ),
            name="decision_memory_save",
        )
        self._pending_tasks.add(task)
        task.add_done_callback(self._pending_tasks.discard)

    # ==================================================================
    # Flush pending background saves
    # ==================================================================

    async def drain(self, timeout_s: float = 10.0) -> None:
        """Await all pending background saves with a soft timeout.

        Call this before shutting down the event loop to ensure no saves
        are silently dropped.
        """
        if not self._pending_tasks:
            return
        logger.debug(
            "[DecisionCache] draining %d pending save(s)…",
            len(self._pending_tasks),
        )
        done, _ = await asyncio.wait(
            self._pending_tasks, timeout=timeout_s,
        )
        if self._pending_tasks:
            logger.warning(
                "[DecisionCache] %d save(s) did not complete within %.1fs",
                len(self._pending_tasks), timeout_s,
            )

    # ==================================================================
    # Prune & invalidate
    # ==================================================================

    async def prune(self, max_age_days: int | None = None) -> int:
        """Remove expired entries from all JSONL files.

        Returns the number of entries removed.
        """
        ttl = max_age_days if max_age_days is not None else self.ttl_days
        async with self._lock:
            removed = await asyncio.to_thread(self._prune_sync, ttl)
            self._index = await asyncio.to_thread(self._build_index)
            if removed:
                self._saved_this_session.clear()
        return removed

    def _prune_sync(self, ttl_days: int) -> int:
        removed = 0
        for path in self._all_jsonl_files():
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
                kept: list[str] = []
                for line in lines:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = DecisionMemory.from_dict(json.loads(line))
                        if entry.is_expired(ttl_days):
                            removed += 1
                        else:
                            kept.append(json.dumps(entry.to_dict(), ensure_ascii=False))
                    except Exception:
                        kept.append(line)  # preserve unparseable lines
                if kept:
                    path.write_text("\n".join(kept) + "\n", encoding="utf-8")
                else:
                    path.unlink(missing_ok=True)
            except OSError:
                continue
        return removed

    async def invalidate(
        self,
        plan: "SynthesisPlan",
        environment: "EnvironmentContext",
    ) -> bool:
        """Remove entries matching a plan and environment.

        Exact-key removal is followed by stored plan metadata so the MCP
        invalidation API can reconstruct a plan without knowing every step.
        Returns ``True`` if one or more entries were removed.
        """
        key = self.plan_cache_key(plan, environment, self.namespace)
        async with self._lock:
            found = await asyncio.to_thread(
                self._remove_plan_sync, key, plan, environment,
            )
            if found:
                if self._index is not None:
                    self._index = await asyncio.to_thread(self._build_index)
                self._saved_this_session.clear()
        return found

    def _remove_plan_sync(
        self,
        key: str,
        plan: "SynthesisPlan",
        environment: "EnvironmentContext",
    ) -> bool:
        found = False
        expected_title = (getattr(plan, "title", "") or "").strip().lower()
        expected_objective = (getattr(plan, "objective", "") or "").strip().lower()
        expected_quantities = sorted(
            f"{r.name.lower().strip()}:{(r.quantity or '').lower().strip()}"
            for r in (plan.all_reagents or [])
        )
        expected_tier = _tier_str(environment)
        expected_environment = _environment_cache_payload(environment)

        for path in self._all_jsonl_files():
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
                kept: list[str] = []
                removed_from_file = False
                for line in lines:
                    stripped = line.strip()
                    if not stripped:
                        continue
                    try:
                        data = json.loads(stripped)
                        entry = DecisionMemory.from_dict(data)
                        metadata_match = (
                            entry.version == _CACHE_KEY_VERSION
                            and entry.namespace == self.namespace
                            and entry.environment_payload == expected_environment
                            and entry.plan_title.strip().lower() == expected_title
                            and entry.reagent_quantities == expected_quantities
                            and entry.safety_tier == expected_tier
                            and (
                                not expected_objective
                                or not entry.objective
                                or entry.objective.strip().lower() == expected_objective
                            )
                        )
                        if data.get("key") == key or metadata_match:
                            found = True
                            removed_from_file = True
                            continue  # skip — removed
                    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
                        pass
                    kept.append(stripped)
                if removed_from_file:
                    if kept:
                        path.write_text("\n".join(kept) + "\n", encoding="utf-8")
                    else:
                        path.unlink(missing_ok=True)
            except OSError:
                continue
        return found

    # ==================================================================
    # Stats
    # ==================================================================

    def stats(self) -> dict[str, Any]:
        """Return basic cache statistics (blocking — call via to_thread)."""
        total = 0
        expired = 0
        by_decision: dict[str, int] = {}
        for path in self._all_jsonl_files():
            try:
                with path.open("r", encoding="utf-8") as fh:
                    for line in fh:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            entry = DecisionMemory.from_dict(json.loads(line))
                            total += 1
                            if entry.is_expired(self.ttl_days):
                                expired += 1
                            else:
                                by_decision[entry.decision] = (
                                    by_decision.get(entry.decision, 0) + 1
                                )
                        except Exception:
                            continue
            except OSError:
                continue
        return {
            "total_entries": total,
            "expired_entries": expired,
            "live_entries": total - expired,
            "by_decision": by_decision,
            "memory_dir": str(self.memory_dir),
            "ttl_days": self.ttl_days,
        }

    # ==================================================================
    # Internal file helpers
    # ==================================================================

    def _monthly_file(self) -> Path:
        month_tag = datetime.now(tz=timezone.utc).strftime("%Y-%m")
        return self.memory_dir / f"{month_tag}.jsonl"

    def _all_jsonl_files(self) -> list[Path]:
        """All existing JSONL files, oldest first so newer entries win."""
        if not self.memory_dir.exists():
            return []
        return sorted(self.memory_dir.glob("*.jsonl"))

    def _append_entry(self, entry: DecisionMemory) -> None:
        """Append one JSON line to the monthly JSONL file.

        Called under ``self._lock`` so concurrent writes never interleave.
        """
        target = self._monthly_file()
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry.to_dict(), ensure_ascii=False) + "\n")

    # ==================================================================
    # Data conversion
    # ==================================================================

    @staticmethod
    def _build_entry(
        plan_key: str,
        instruction_key: str,
        plan: "SynthesisPlan",
        environment: "EnvironmentContext",
        result: "ConsensusResult",
        *,
        namespace: str = "",
    ) -> DecisionMemory:
        """Distil a ConsensusResult into a lean DecisionMemory record."""
        from chemconsensus.models.schemas import ConsensusDecision

        decision_str = (
            result.decision.value
            if hasattr(result.decision, "value")
            else str(result.decision)
        ).lower()

        # De-duplicate issues across all sub-reports.
        seen: set[str] = set()
        issues: list[dict[str, str]] = []
        for report in result.safety_reports:
            for issue in report.issues:
                desc = issue.description[:200]
                if desc not in seen:
                    seen.add(desc)
                    issues.append({
                        "description": desc,
                        "risk_level": (
                            issue.risk_level.value
                            if hasattr(issue.risk_level, "value")
                            else str(issue.risk_level)
                        ),
                        "agent": getattr(issue, "agent_source", "") or "",
                        "recommendation": (issue.recommendation or "")[:200],
                    })

        reagent_quantities = sorted(
            f"{r.name.lower().strip()}:{(r.quantity or '').lower().strip()}"
            for r in (plan.all_reagents or [])
        )

        return DecisionMemory(
            key=plan_key,
            instruction_key=instruction_key,
            decision=decision_str,
            is_safe=result.decision == ConsensusDecision.APPROVE,
            arbiter_reasoning=(result.arbiter_reasoning or "")[:1_000],
            safety_issues_summary=issues,
            plan_title=getattr(plan, "title", "") or "",
            reagent_names=sorted(
                r.name.lower().strip() for r in (plan.all_reagents or [])
            ),
            reagent_quantities=reagent_quantities,
            safety_tier=_tier_str(environment),
            overall_confidence=result.overall_confidence,
            rounds_taken=result.rounds_taken,
            objective=getattr(plan, "objective", "") or "",
            result_payload=result.model_dump(mode="json"),
            namespace=namespace,
            environment_payload=_environment_cache_payload(environment),
        )

    @staticmethod
    def _reconstruct_result(entry: DecisionMemory) -> "ConsensusResult":
        """Restore the complete cached result, with a cache-hit marker."""
        from chemconsensus.models.schemas import (
            ConsensusDecision,
            ConsensusResult,
            RiskLevel,
            SafetyIssue,
            SafetyReport,
        )

        cached_date = datetime.fromtimestamp(
            entry.created_at, tz=timezone.utc,
        ).date()
        cache_metadata = {
            "from_cache": True,
            "cache_key": entry.key,
            "instruction_key": entry.instruction_key,
            "cached_at": entry.created_at,
            "cache_version": entry.version,
        }
        if entry.result_payload:
            result = ConsensusResult.model_validate(entry.result_payload)
            result.arbiter_reasoning = (
                f"[FROM CACHE — {cached_date}] " + result.arbiter_reasoning
            )
            result.metadata = {**result.metadata, **cache_metadata}
            return result

        decision_enum = ConsensusDecision(entry.decision)
        overall_risk = RiskLevel.LOW if entry.is_safe else RiskLevel.HIGH

        issues = [
            SafetyIssue(
                description=i["description"],
                risk_level=RiskLevel(i.get("risk_level", "low")),
                recommendation=i.get("recommendation", ""),
                agent_source=i.get("agent", ""),
            )
            for i in entry.safety_issues_summary
        ]

        cached_report = SafetyReport(
            agent_name="DecisionCache",
            agent_key="decision_cache",
            overall_risk=overall_risk,
            issues=issues,
            is_safe=entry.is_safe,
            summary=(
                f"[Cached result from {cached_date}] "
                f"{entry.arbiter_reasoning[:300]}"
            ),
            confidence_score=entry.overall_confidence,
        )

        return ConsensusResult(
            decision=decision_enum,
            rounds_taken=entry.rounds_taken,
            overall_confidence=entry.overall_confidence,
            arbiter_reasoning=(
                f"[FROM CACHE — {cached_date}] "
                + entry.arbiter_reasoning
            ),
            human_alert_message="",
            safety_reports=[cached_report],
            metadata=cache_metadata,
        )
