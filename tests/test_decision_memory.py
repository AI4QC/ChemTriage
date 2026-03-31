"""Tests for DecisionMemoryCache v2 — comprehensive coverage.

Run with:  pytest tests/test_decision_memory.py -v
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import pytest

from chemconsensus.consensus.decision_memory import (
    DecisionMemoryCache,
    DecisionMemory,
    _CACHEABLE_DECISIONS,
)
from chemconsensus.models.schemas import (
    ConsensusDecision,
    ConsensusResult,
    EnvironmentContext,
    Reagent,
    RiskLevel,
    SafetyIssue,
    SafetyReport,
    SafetyTier,
    SynthesisPlan,
    SynthesisStep,
)


# ======================================================================
# Fixtures
# ======================================================================


def _make_plan(
    title: str = "Test Plan",
    objective: str = "Synthesise acetylsalicylic acid",
    reagent_names: list[str] | None = None,
    reagent_quantities: list[str] | None = None,
) -> SynthesisPlan:
    names = reagent_names or ["salicylic acid", "acetic anhydride"]
    quantities = reagent_quantities or ["10 g"] * len(names)
    reagents = [
        Reagent(name=n, formula="", quantity=q)
        for n, q in zip(names, quantities)
    ]
    return SynthesisPlan(
        title=title,
        objective=objective,
        steps=[SynthesisStep(step_number=1, description="Mix", reagents=reagents)],
        all_reagents=reagents,
    )


def _make_env(tier: SafetyTier = SafetyTier.INDUSTRIAL) -> EnvironmentContext:
    return EnvironmentContext(safety_tier=tier)


def _make_result(
    decision: ConsensusDecision = ConsensusDecision.APPROVE,
    plan: SynthesisPlan | None = None,
) -> ConsensusResult:
    plan = plan or _make_plan()
    report = SafetyReport(
        agent_name="Toxicologist",
        agent_key="toxicologist",
        overall_risk=RiskLevel.LOW,
        issues=[
            SafetyIssue(
                description="Low irritant",
                risk_level=RiskLevel.LOW,
                recommendation="Use gloves",
            )
        ],
        is_safe=True,
        summary="No critical issues.",
    )
    return ConsensusResult(
        decision=decision,
        rounds_taken=1,
        final_plan=plan,
        safety_reports=[report],
        arbiter_reasoning="Plan meets all safety requirements.",
        overall_confidence=0.92,
    )


@pytest.fixture
def cache_dir(tmp_path: Path) -> Path:
    return tmp_path / "decisions"


@pytest.fixture
def cache(cache_dir: Path) -> DecisionMemoryCache:
    return DecisionMemoryCache(memory_dir=cache_dir, ttl_days=30)


# ======================================================================
# 1. Basic miss / hit (plan-level)
# ======================================================================


@pytest.mark.asyncio
async def test_plan_lookup_miss_on_empty_cache(cache: DecisionMemoryCache) -> None:
    """Empty cache must always return None."""
    result = await cache.lookup(_make_plan(), _make_env())
    assert result is None


@pytest.mark.asyncio
async def test_plan_save_and_hit(cache: DecisionMemoryCache) -> None:
    """After save, the same plan+env pair produces a HIT."""
    plan = _make_plan()
    env = _make_env()
    res = _make_result(plan=plan)

    await cache.extract_and_save(plan, env, res)

    cached = await cache.lookup(plan, env)
    assert cached is not None
    assert cached.decision == ConsensusDecision.APPROVE
    assert cached.metadata.get("from_cache") is True
    assert "FROM CACHE" in cached.arbiter_reasoning


# ======================================================================
# 2. Instruction-level cache (the 90% path — string instructions)
# ======================================================================


@pytest.mark.asyncio
async def test_instruction_level_save_and_hit(cache: DecisionMemoryCache) -> None:
    """String instruction key should hit after save with instruction_text."""
    plan = _make_plan()
    env = _make_env()
    res = _make_result(plan=plan)
    instruction = "Synthesise aspirin from salicylic acid"

    await cache.extract_and_save(
        plan, env, res, instruction_text=instruction,
    )

    cached = await cache.lookup_by_instruction(instruction, env)
    assert cached is not None
    assert cached.decision == ConsensusDecision.APPROVE
    assert cached.metadata.get("instruction_key") != ""


@pytest.mark.asyncio
async def test_instruction_lookup_miss_different_text(cache: DecisionMemoryCache) -> None:
    """Different instruction text must miss even with same plan."""
    plan = _make_plan()
    env = _make_env()
    res = _make_result(plan=plan)

    await cache.extract_and_save(
        plan, env, res, instruction_text="Synthesise aspirin",
    )

    cached = await cache.lookup_by_instruction("Make paracetamol", env)
    assert cached is None


# ======================================================================
# 3. SAFETY-CRITICAL: quantity-sensitive keys
# ======================================================================


def test_different_quantities_produce_different_keys(cache: DecisionMemoryCache) -> None:
    """10 mL vs 10 L must produce different cache keys — safety critical."""
    env = _make_env()
    plan_small = _make_plan(
        reagent_names=["acetic anhydride"],
        reagent_quantities=["10 mL"],
    )
    plan_large = _make_plan(
        reagent_names=["acetic anhydride"],
        reagent_quantities=["10 L"],
    )

    key_small = DecisionMemoryCache.plan_cache_key(plan_small, env)
    key_large = DecisionMemoryCache.plan_cache_key(plan_large, env)

    assert key_small != key_large, (
        "Different reagent quantities MUST produce different cache keys"
    )


@pytest.mark.asyncio
async def test_quantity_change_causes_miss(cache: DecisionMemoryCache) -> None:
    """A cached approval at 10 mL must NOT be served for 10 L."""
    env = _make_env()
    plan_small = _make_plan(
        reagent_names=["acetic anhydride"],
        reagent_quantities=["10 mL"],
    )
    plan_large = _make_plan(
        reagent_names=["acetic anhydride"],
        reagent_quantities=["10 L"],
    )

    await cache.extract_and_save(plan_small, env, _make_result(plan=plan_small))

    # Must NOT hit for a different quantity
    cached = await cache.lookup(plan_large, env)
    assert cached is None, "Scale-up must miss cache — safety critical"


# ======================================================================
# 4. TTL expiry
# ======================================================================


@pytest.mark.asyncio
async def test_ttl_expiry(cache_dir: Path) -> None:
    """Entries older than ttl_days must not be served."""
    cache = DecisionMemoryCache(memory_dir=cache_dir, ttl_days=30)
    plan = _make_plan()
    env = _make_env()

    # Manually write an expired entry
    key = DecisionMemoryCache.plan_cache_key(plan, env)
    entry = DecisionMemoryCache._build_entry(key, "", plan, env, _make_result(plan=plan))
    entry.created_at = time.time() - (31 * 86_400)

    cache_dir.mkdir(parents=True, exist_ok=True)
    expired_file = cache_dir / "2020-01.jsonl"
    expired_file.write_text(
        json.dumps(entry.to_dict()) + "\n", encoding="utf-8",
    )

    cache2 = DecisionMemoryCache(memory_dir=cache_dir, ttl_days=30)
    cached = await cache2.lookup(plan, env)
    assert cached is None, "Expired entry must NOT be served"


# ======================================================================
# 5. ESCALATE / ACTIVE_PROBE never cached
# ======================================================================


@pytest.mark.asyncio
async def test_escalate_not_cached(cache: DecisionMemoryCache) -> None:
    """ESCALATE is too uncertain to cache."""
    plan = _make_plan()
    env = _make_env()
    res = _make_result(decision=ConsensusDecision.ESCALATE, plan=plan)

    await cache.extract_and_save(plan, env, res)

    stats = await asyncio.to_thread(cache.stats)
    assert stats["total_entries"] == 0


@pytest.mark.asyncio
async def test_active_probe_not_cached(cache: DecisionMemoryCache) -> None:
    """ACTIVE_PROBE must also be skipped."""
    plan = _make_plan()
    env = _make_env()
    res = _make_result(decision=ConsensusDecision.ACTIVE_PROBE, plan=plan)

    await cache.extract_and_save(plan, env, res)

    stats = await asyncio.to_thread(cache.stats)
    assert stats["total_entries"] == 0


# ======================================================================
# 6. Key collision resistance
# ======================================================================


def test_different_reagents_different_keys(cache: DecisionMemoryCache) -> None:
    env = _make_env()
    plan_a = _make_plan(reagent_names=["sulfuric acid", "methanol"])
    plan_b = _make_plan(reagent_names=["acetone", "hydrogen peroxide"])

    key_a = DecisionMemoryCache.plan_cache_key(plan_a, env)
    key_b = DecisionMemoryCache.plan_cache_key(plan_b, env)
    assert key_a != key_b


def test_different_tiers_different_keys(cache: DecisionMemoryCache) -> None:
    plan = _make_plan()
    key_ind = DecisionMemoryCache.plan_cache_key(plan, _make_env(SafetyTier.INDUSTRIAL))
    key_aca = DecisionMemoryCache.plan_cache_key(plan, _make_env(SafetyTier.ACADEMIC))
    assert key_ind != key_aca


def test_key_deterministic(cache: DecisionMemoryCache) -> None:
    plan = _make_plan()
    env = _make_env()
    assert (
        DecisionMemoryCache.plan_cache_key(plan, env)
        == DecisionMemoryCache.plan_cache_key(plan, env)
    )


def test_instruction_key_namespaced() -> None:
    """Instruction keys and plan keys must not collide by construction."""
    plan = _make_plan()
    env = _make_env()
    plan_key = DecisionMemoryCache.plan_cache_key(plan, env)
    instr_key = DecisionMemoryCache.instruction_cache_key(
        "Synthesise aspirin", env,
    )
    assert plan_key != instr_key


# ======================================================================
# 7. Session-level double-extract guard
# ======================================================================


@pytest.mark.asyncio
async def test_no_double_extract(cache: DecisionMemoryCache) -> None:
    """Second save in same session is a no-op."""
    plan = _make_plan()
    env = _make_env()
    res = _make_result(plan=plan)

    await cache.extract_and_save(plan, env, res)
    await cache.extract_and_save(plan, env, res)

    stats = await asyncio.to_thread(cache.stats)
    assert stats["total_entries"] == 1


# ======================================================================
# 8. Disabled cache
# ======================================================================


@pytest.mark.asyncio
async def test_disabled_cache(tmp_path: Path) -> None:
    """enabled=False → never hit, never save."""
    cache = DecisionMemoryCache(memory_dir=tmp_path / "off", enabled=False)
    plan = _make_plan()
    env = _make_env()
    res = _make_result(plan=plan)

    await cache.extract_and_save(plan, env, res)
    assert await cache.lookup(plan, env) is None
    assert await cache.lookup_by_instruction("anything", env) is None


# ======================================================================
# 9. Write lock serialisation
# ======================================================================


@pytest.mark.asyncio
async def test_concurrent_writes_serialised(cache: DecisionMemoryCache) -> None:
    """Multiple concurrent saves must not corrupt the JSONL file."""
    env = _make_env()
    plans = [
        _make_plan(
            reagent_names=[f"reagent_{i}"],
            reagent_quantities=[f"{i} g"],
        )
        for i in range(5)
    ]
    tasks = [
        cache.extract_and_save(p, env, _make_result(plan=p))
        for p in plans
    ]
    await asyncio.gather(*tasks)

    stats = await asyncio.to_thread(cache.stats)
    assert stats["total_entries"] == 5, "All 5 concurrent writes must succeed"

    # Verify every line is valid JSON
    for path in cache._all_jsonl_files():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                json.loads(line)  # raises on corruption


# ======================================================================
# 10. In-memory index
# ======================================================================


@pytest.mark.asyncio
async def test_index_built_once_then_o1(cache: DecisionMemoryCache) -> None:
    """After save + lookup, the index is populated and subsequent lookups
    don't re-scan files."""
    plan = _make_plan()
    env = _make_env()
    await cache.extract_and_save(plan, env, _make_result(plan=plan))

    # First lookup builds the index
    cached = await cache.lookup(plan, env)
    assert cached is not None
    assert cache._index is not None

    index_id = id(cache._index)

    # Second lookup reuses the same index object
    cached2 = await cache.lookup(plan, env)
    assert cached2 is not None
    assert id(cache._index) == index_id, "Index must not be rebuilt"


# ======================================================================
# 11. schedule_save + drain
# ======================================================================


@pytest.mark.asyncio
async def test_schedule_save_and_drain(cache: DecisionMemoryCache) -> None:
    """schedule_save queues a tracked task; drain awaits it."""
    plan = _make_plan()
    env = _make_env()

    cache.schedule_save(plan, env, _make_result(plan=plan))
    assert len(cache._pending_tasks) >= 1, "Task must be tracked"

    await cache.drain(timeout_s=5.0)
    assert len(cache._pending_tasks) == 0, "Tasks must clear after drain"

    stats = await asyncio.to_thread(cache.stats)
    assert stats["total_entries"] == 1


# ======================================================================
# 12. Prune
# ======================================================================


@pytest.mark.asyncio
async def test_prune_removes_expired(cache_dir: Path) -> None:
    """prune() removes entries older than TTL."""
    cache = DecisionMemoryCache(memory_dir=cache_dir, ttl_days=30)
    plan = _make_plan()
    env = _make_env()

    # Write a fresh entry
    await cache.extract_and_save(plan, env, _make_result(plan=plan))

    # Write an expired entry manually
    old_key = "expired_key_000"
    old_entry = DecisionMemory(
        key=old_key,
        instruction_key="",
        decision="approve",
        is_safe=True,
        arbiter_reasoning="old",
        safety_issues_summary=[],
        plan_title="Old Plan",
        reagent_names=[],
        reagent_quantities=[],
        safety_tier="industrial",
        overall_confidence=1.0,
        rounds_taken=1,
        created_at=time.time() - (60 * 86_400),  # 60 days old
    )
    for f in cache._all_jsonl_files():
        with f.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(old_entry.to_dict()) + "\n")
        break

    stats_before = await asyncio.to_thread(cache.stats)
    assert stats_before["total_entries"] == 2

    removed = await cache.prune()
    assert removed == 1

    stats_after = await asyncio.to_thread(cache.stats)
    assert stats_after["total_entries"] == 1
    assert stats_after["live_entries"] == 1


# ======================================================================
# 13. Invalidate
# ======================================================================


@pytest.mark.asyncio
async def test_invalidate(cache: DecisionMemoryCache) -> None:
    """invalidate() removes a specific entry by plan key."""
    plan = _make_plan()
    env = _make_env()

    await cache.extract_and_save(plan, env, _make_result(plan=plan))
    assert await cache.lookup(plan, env) is not None

    found = await cache.invalidate(plan, env)
    assert found is True

    assert await cache.lookup(plan, env) is None


@pytest.mark.asyncio
async def test_invalidate_nonexistent(cache: DecisionMemoryCache) -> None:
    """invalidate() returns False when the key does not exist."""
    plan = _make_plan()
    env = _make_env()
    found = await cache.invalidate(plan, env)
    assert found is False


# ======================================================================
# 14. Schema v1 backward compatibility
# ======================================================================


@pytest.mark.asyncio
async def test_v1_entry_loads_but_misses_v2_key(cache_dir: Path) -> None:
    """A v1 entry (no instruction_key, no reagent_quantities) can be
    deserialised, but won't match a v2 plan-level key because v2 keys
    include quantities.  This is the safe behaviour — stale v1 entries
    expire naturally via TTL."""
    v1_data = {
        "key": "legacy_v1_key_abc123",
        "decision": "approve",
        "is_safe": True,
        "arbiter_reasoning": "old analysis",
        "safety_issues_summary": [],
        "plan_title": "Old Plan",
        "reagent_names": ["salicylic acid"],
        "safety_tier": "industrial",
        "overall_confidence": 0.9,
        "rounds_taken": 1,
        "created_at": time.time(),
        "version": 1,
        # No instruction_key, no reagent_quantities — v1 schema
    }

    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / "2020-01.jsonl").write_text(
        json.dumps(v1_data) + "\n", encoding="utf-8",
    )

    cache = DecisionMemoryCache(memory_dir=cache_dir, ttl_days=3650)  # very long TTL

    # The entry deserialises fine
    entry = DecisionMemory.from_dict(v1_data)
    assert entry.version == 1
    assert entry.instruction_key == ""
    assert entry.reagent_quantities == []

    # But a v2 plan-level lookup produces a different key (includes quantities)
    plan = _make_plan(reagent_names=["salicylic acid"], reagent_quantities=["10 g"])
    env = _make_env()
    cached = await cache.lookup(plan, env)
    assert cached is None, "v1 entries should not match v2 keys (quantity mismatch)"
