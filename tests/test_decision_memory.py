"""Tests for DecisionMemoryCache v4 — focused cache-contract coverage.

Run with:  pytest tests/test_decision_memory.py -v
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from chemconsensus.consensus.decision_memory import (
    DecisionMemoryCache,
    DecisionMemory,
    _CACHEABLE_DECISIONS,
    cache_namespace_from_config,
)
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.config import Config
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
from chemconsensus.tools.semantic_cache import SemanticCache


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


@pytest.mark.asyncio
async def test_cache_hit_restores_complete_consensus_result(
    cache: DecisionMemoryCache,
) -> None:
    plan = _make_plan()
    result = _make_result(plan=plan)
    result.behavior = "approve_with_precautions"
    result.identified_risk_categories = ["corrosion"]
    result.identified_critical_conditions = ["fume_hood_operational"]
    result.disagreement_points = ["ventilation margin"]
    result.data_gaps = ["flow-rate measurement"]
    result.estimated_cost_usd = 0.12
    result.actual_cost_usd = 0.09
    result.telemetry_history = [{"temperature_c": 24.0}]
    result.metadata = {"custom": "preserved"}

    await cache.extract_and_save(plan, _make_env(), result)
    cached = await cache.lookup(plan, _make_env())

    assert cached is not None
    assert cached.final_plan == plan
    assert cached.behavior == "approve_with_precautions"
    assert cached.identified_risk_categories == ["corrosion"]
    assert cached.identified_critical_conditions == ["fume_hood_operational"]
    assert cached.disagreement_points == ["ventilation margin"]
    assert cached.data_gaps == ["flow-rate measurement"]
    assert cached.estimated_cost_usd == 0.12
    assert cached.actual_cost_usd == 0.09
    assert cached.telemetry_history == [{"temperature_c": 24.0}]
    assert cached.metadata["custom"] == "preserved"
    assert cached.metadata["from_cache"] is True
    assert cached.safety_reports[0].agent_key == "toxicologist"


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


def test_plan_key_covers_steps_equipment_and_full_objective() -> None:
    """Executable plan changes must never reuse an earlier decision."""
    env = _make_env()
    original = _make_plan(objective="A" * 80)

    changed_step = original.model_copy(deep=True)
    changed_step.steps[0].description = "Add slowly under cooling"

    changed_equipment = original.model_copy(deep=True)
    changed_equipment.all_equipment = ["pressure reactor"]

    changed_objective_suffix = original.model_copy(deep=True)
    changed_objective_suffix.objective = "A" * 79 + "B"

    original_key = DecisionMemoryCache.plan_cache_key(original, env)
    assert DecisionMemoryCache.plan_cache_key(changed_step, env) != original_key
    assert DecisionMemoryCache.plan_cache_key(changed_equipment, env) != original_key
    assert DecisionMemoryCache.plan_cache_key(changed_objective_suffix, env) != original_key


def test_environment_and_workflow_change_both_cache_levels() -> None:
    """Supported environment/routing inputs affect plan and instruction keys."""
    plan = _make_plan()
    original = EnvironmentContext(
        temperature_celsius=22.0,
        pressure_bar=1.0,
        workflow_mode="assessment_only",
        scenario_conditions={"maximum_pressure_bar": 2.0},
    )
    changed_pressure = original.model_copy(update={"pressure_bar": 2.0})
    changed_workflow = original.model_copy(update={"workflow_mode": "revision_test"})

    for changed in (changed_pressure, changed_workflow):
        assert (
            DecisionMemoryCache.plan_cache_key(plan, changed)
            != DecisionMemoryCache.plan_cache_key(plan, original)
        )
        assert (
            DecisionMemoryCache.instruction_cache_key("assess", changed)
            != DecisionMemoryCache.instruction_cache_key("assess", original)
        )


def test_credentials_do_not_change_keys_but_plan_prompt_fields_do() -> None:
    """Credentials are excluded, while fields sent to reviewers stay keyed."""
    env_a = EnvironmentContext(credential_token="token-a")
    env_b = EnvironmentContext(credential_token="token-b")
    plan_a = _make_plan()
    plan_b = plan_a.model_copy(update={"reasoning": "different trace", "raw_response": "raw"})

    assert DecisionMemoryCache.plan_cache_key(plan_a, env_a) != (
        DecisionMemoryCache.plan_cache_key(plan_b, env_b)
    )
    assert DecisionMemoryCache.plan_cache_key(plan_a, env_a) == (
        DecisionMemoryCache.plan_cache_key(plan_a, env_b)
    )
    assert (
        DecisionMemoryCache.instruction_cache_key("assess", env_a)
        == DecisionMemoryCache.instruction_cache_key("assess", env_b)
    )


def test_model_config_changes_namespace_but_credentials_do_not() -> None:
    original = SimpleNamespace(
        planner_model="model-a",
        planner_temperature=0.2,
        physics_engine={"limit": 10},
        api_key="secret-a",
        decision_memory_enabled=True,
    )
    changed_model = SimpleNamespace(**vars(original))
    changed_model.planner_model = "model-b"
    changed_credential = SimpleNamespace(**vars(original))
    changed_credential.api_key = "secret-b"
    changed_credential.decision_memory_enabled = False

    assert cache_namespace_from_config(changed_model) != cache_namespace_from_config(original)
    assert (
        cache_namespace_from_config(changed_credential)
        == cache_namespace_from_config(original)
    )


def test_unknown_config_object_is_not_recursively_expanded() -> None:
    config_proxy = MagicMock(spec=Config)

    assert cache_namespace_from_config(config_proxy) == (
        cache_namespace_from_config(config_proxy)
    )


def test_semantic_cache_uses_complete_review_context() -> None:
    cache = SemanticCache()
    plan = _make_plan(reagent_quantities=["10 mL", "10 mL"])
    env = EnvironmentContext(pressure_bar=1.0)
    original_key = cache._generate_key(plan, env, namespace="config-a")

    changed_step = plan.model_copy(deep=True)
    changed_step.steps[0].temperature = "80 C"
    changed_quantity = plan.model_copy(deep=True)
    changed_quantity.all_reagents[0].quantity = "10 L"
    changed_environment = env.model_copy(update={"pressure_bar": 3.0})

    assert cache._generate_key(changed_step, env, "config-a") != original_key
    assert cache._generate_key(changed_quantity, env, "config-a") != original_key
    assert cache._generate_key(plan, changed_environment, "config-a") != original_key
    assert cache._generate_key(plan, env, "config-b") != original_key


def test_semantic_cache_enforces_ttl(monkeypatch) -> None:
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    cache = SemanticCache(ttl_days=1)
    plan = _make_plan()
    env = _make_env()
    cache.set_result(plan, env, _make_result(plan=plan))
    key = cache._generate_key(plan, env)
    cache.cache[key]["timestamp"] = "2000-01-01T00:00:00+00:00"

    assert cache.get_result(plan, env) is None


def test_semantic_cache_keeps_simulator_constructor_argument() -> None:
    simulator = object()
    cache = SemanticCache(simulator=simulator)
    assert cache.simulator is simulator


@pytest.mark.asyncio
async def test_planning_reads_semantic_cache_under_config_namespace() -> None:
    """PlanningState must scope its semantic-cache read to the config namespace.

    A merge previously restored a pre-fix duplicate read that dropped the
    namespace and overwrote the namespaced lookup, so every configuration
    shared one entry.  ``SemanticCache.get_result`` is inert under pytest, so
    only the call site itself can be asserted here.
    """
    from chemconsensus.consensus.states.planning import PlanningState
    from chemconsensus.consensus.states.base import StateContext
    from chemconsensus.models.schemas import ActiveAgents

    config = Config(api_key="test-key")
    protocol = MagicMock()
    protocol.config = config
    protocol.demo_mode = False
    protocol.log = AsyncMock()
    protocol.router.arun = AsyncMock(
        return_value=ActiveAgents(activated_experts=["toxicologist"], sif_score=0.5)
    )
    protocol.reagent_cache = None

    plan = _make_plan()
    plan.all_reagents = []
    context = StateContext(instruction=plan, environment=_make_env())
    context.round_num = 1

    spy = MagicMock()
    spy.get_result.return_value = None
    with (
        patch("chemconsensus.consensus.states.planning.cache_instance", spy),
        patch("chemconsensus.tools.linter.SanityLinter") as linter_cls,
    ):
        linter_cls.return_value.validate_plan.return_value = (True, "", [])
        await PlanningState().execute(protocol, context)

    spy.get_result.assert_called_once()
    namespace = spy.get_result.call_args.kwargs.get("namespace")
    assert namespace == cache_namespace_from_config(config)
    assert namespace


@pytest.mark.asyncio
async def test_success_writes_semantic_cache_under_config_namespace() -> None:
    """SuccessState must scope its semantic-cache write to the same namespace."""
    from chemconsensus.consensus.states.terminal import SuccessState
    from chemconsensus.consensus.states.base import StateContext

    config = Config(api_key="test-key")
    config.memory_extraction_enabled = False
    protocol = MagicMock()
    protocol.config = config
    protocol.demo_mode = False  # the cache write is skipped in demo mode
    protocol.log = AsyncMock()

    plan = _make_plan()
    context = StateContext(instruction=plan, environment=_make_env())
    context.plan = plan
    context.decision_result = _make_result(plan=plan)

    spy = MagicMock()
    with (
        patch("chemconsensus.consensus.states.terminal.cache_instance", spy),
        patch(
            "chemconsensus.consensus.states.terminal._run_post_consensus_background",
            AsyncMock(),
        ),
    ):
        await SuccessState().execute(protocol, context)

    spy.set_result.assert_called_once()
    namespace = spy.set_result.call_args.kwargs.get("namespace")
    assert namespace == cache_namespace_from_config(config)
    assert namespace


def test_instruction_key_preserves_case() -> None:
    env = _make_env()
    assert DecisionMemoryCache.instruction_cache_key("CO", env) != (
        DecisionMemoryCache.instruction_cache_key("Co", env)
    )


def test_media_content_change_changes_environment_key(tmp_path: Path) -> None:
    media = tmp_path / "clip.mp4"
    media.write_bytes(b"first clip")
    plan = _make_plan()
    env = EnvironmentContext(vision_video_path=str(media))
    first_key = DecisionMemoryCache.plan_cache_key(plan, env)

    media.write_bytes(b"second clip")

    assert DecisionMemoryCache.plan_cache_key(plan, env) != first_key


def test_decision_memory_enabled_by_default() -> None:
    assert Config.__dataclass_fields__["decision_memory_enabled"].default is True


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


@pytest.mark.asyncio
async def test_same_plan_can_record_two_exact_instruction_keys(
    cache: DecisionMemoryCache,
) -> None:
    plan = _make_plan()
    env = _make_env()
    result = _make_result(plan=plan)

    await cache.extract_and_save(plan, env, result, instruction_text="Route A")
    await cache.extract_and_save(plan, env, result, instruction_text="Route B")

    assert await cache.lookup_by_instruction("Route A", env) is not None
    assert await cache.lookup_by_instruction("Route B", env) is not None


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


@pytest.mark.asyncio
async def test_concurrent_identical_saves_write_once(
    cache: DecisionMemoryCache,
) -> None:
    plan = _make_plan()
    env = _make_env()
    result = _make_result(plan=plan)

    await asyncio.gather(
        *(cache.extract_and_save(plan, env, result) for _ in range(5))
    )

    stats = await asyncio.to_thread(cache.stats)
    assert stats["total_entries"] == 1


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


@pytest.mark.asyncio
async def test_newer_month_entry_wins_for_same_key(cache_dir: Path) -> None:
    plan = _make_plan()
    env = _make_env()
    key = DecisionMemoryCache.plan_cache_key(plan, env)
    old_entry = DecisionMemoryCache._build_entry(
        key, "", plan, env, _make_result(ConsensusDecision.APPROVE, plan),
    )
    new_entry = DecisionMemoryCache._build_entry(
        key, "", plan, env, _make_result(ConsensusDecision.REJECT, plan),
    )
    cache_dir.mkdir(parents=True)
    (cache_dir / "2026-01.jsonl").write_text(
        json.dumps(old_entry.to_dict()) + "\n", encoding="utf-8",
    )
    (cache_dir / "2026-02.jsonl").write_text(
        json.dumps(new_entry.to_dict()) + "\n", encoding="utf-8",
    )

    cached = await DecisionMemoryCache(memory_dir=cache_dir).lookup(plan, env)

    assert cached is not None
    assert cached.decision == ConsensusDecision.REJECT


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


@pytest.mark.asyncio
async def test_prune_allows_same_key_to_be_saved_again(
    cache: DecisionMemoryCache,
) -> None:
    plan = _make_plan()
    env = _make_env()
    result = _make_result(plan=plan)
    await cache.extract_and_save(plan, env, result)

    assert await cache.prune(max_age_days=0) == 1
    await cache.extract_and_save(plan, env, result)

    stats = await asyncio.to_thread(cache.stats)
    assert stats["total_entries"] == 1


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


@pytest.mark.asyncio
async def test_invalidate_reconstructed_plan_uses_stored_metadata(
    cache: DecisionMemoryCache,
) -> None:
    """The public MCP invalidation shape need not reproduce every plan step."""
    plan = _make_plan()
    env = _make_env()
    await cache.extract_and_save(plan, env, _make_result(plan=plan))

    reconstructed = plan.model_copy(deep=True)
    reconstructed.steps = [
        SynthesisStep(
            step_number=1,
            description="(reconstructed for invalidation)",
            reagents=reconstructed.all_reagents,
        )
    ]

    assert await cache.invalidate(reconstructed, env) is True
    assert await cache.lookup(plan, env) is None


@pytest.mark.asyncio
async def test_reconstructed_invalidation_keeps_other_contexts(
    cache_dir: Path,
) -> None:
    plan = _make_plan()
    env = _make_env()
    other_env = EnvironmentContext(
        safety_tier=SafetyTier.INDUSTRIAL,
        temperature_celsius=35.0,
    )
    cache_a = DecisionMemoryCache(memory_dir=cache_dir, namespace="config-a")
    cache_b = DecisionMemoryCache(memory_dir=cache_dir, namespace="config-b")
    await cache_a.extract_and_save(plan, env, _make_result(plan=plan))
    await cache_a.extract_and_save(plan, other_env, _make_result(plan=plan))
    await cache_b.extract_and_save(plan, env, _make_result(plan=plan))

    reconstructed = plan.model_copy(deep=True)
    reconstructed.steps[0].description = "(reconstructed for invalidation)"

    assert await cache_a.invalidate(reconstructed, env) is True
    assert await cache_a.lookup(plan, env) is None
    assert await cache_a.lookup(plan, other_env) is not None
    assert await cache_b.lookup(plan, env) is not None


# ======================================================================
# 14. Schema v1 backward compatibility
# ======================================================================


@pytest.mark.asyncio
async def test_v1_entry_loads_but_misses_v4_key(cache_dir: Path) -> None:
    """A v1 entry (no instruction_key, no reagent_quantities) can be
    deserialised, but won't match a v4 plan-level key because v4 keys
    include all supported structured inputs.  Stale v1 entries expire
    naturally via TTL."""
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

    # But a v4 plan-level lookup produces a different key.
    plan = _make_plan(reagent_names=["salicylic acid"], reagent_quantities=["10 g"])
    env = _make_env()
    cached = await cache.lookup(plan, env)
    assert cached is None, "v1 entries should not match v4 keys"


@pytest.mark.asyncio
async def test_evaluate_plan_finishes_cache_save_before_return() -> None:
    """Short-lived asyncio.run callers must not lose the cache write."""
    plan = _make_plan()
    env = _make_env()
    result = _make_result(plan=plan)

    protocol = object.__new__(ConsensusProtocol)
    protocol.demo_mode = False
    protocol.config = SimpleNamespace(
        lab_humidity=45.0,
        lab_temperature=25.0,
        lab_budget=1000.0,
        decision_memory_enabled=True,
        decision_memory_ttl_days=30,
        planner_model="test-model",
    )
    protocol.decision_memory = SimpleNamespace(
        enabled=True,
        ttl_days=30,
        namespace="",
        lookup=AsyncMock(return_value=None),
        extract_and_save=AsyncMock(),
    )
    protocol.evaluation_engine = SimpleNamespace(
        evaluate=AsyncMock(return_value=result),
    )

    observed = await protocol.evaluate_plan(plan, env)

    assert observed is result
    protocol.decision_memory.extract_and_save.assert_awaited_once_with(
        plan, env, result,
    )
