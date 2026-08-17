from __future__ import annotations

import random
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import chemconsensus.experiment_runners as experiment_runners
from chemconsensus.agents.base import AgentError
from chemconsensus.baseline import SingleAgentBaseline
from chemconsensus.config import Config
from chemconsensus.consensus.states.base import StateContext
from chemconsensus.consensus.states.terminal import EscalationState
from chemconsensus.evaluation_core import compute_metrics, run_consensus_entry
from chemconsensus.experiment_runners import _load_checkpoint, _save_checkpoint
from chemconsensus.models.schemas import (
    ConsensusDecision,
    ConsensusResult,
    EnvironmentContext,
    HazardEntry,
    HazardGroundTruth,
)
from chemconsensus.randomness import current_rng, seeded_rng


def _entry(entry_id: str) -> HazardEntry:
    return HazardEntry(
        id=entry_id,
        instruction="Assess this operation.",
        environment=EnvironmentContext(),
        ground_truth=HazardGroundTruth(is_safe=False),
        expected_decision="reject",
    )


def _agent(agent_key: str) -> SimpleNamespace:
    return SimpleNamespace(
        agent_key=agent_key,
        api_calls=0,
        total_prompt_tokens=0,
        total_completion_tokens=0,
    )


class _Protocol:
    def __init__(self, *, fail: bool = False, internal_error: bool = False) -> None:
        self.fail = fail
        self.internal_error = internal_error
        self.planner = _agent("planner")
        self.arbiter = _agent("arbiter")
        self.router = _agent("router")
        self.calibrator = _agent("calibrator")
        self.corrector = _agent("corrector")
        self.safety_committee: list[SimpleNamespace] = []
        self.decision_memory = SimpleNamespace(enabled=True)
        self.config = SimpleNamespace(decision_memory_enabled=True)

    async def arun(self, instruction: str, environment: EnvironmentContext) -> ConsensusResult:
        del instruction, environment
        self.planner.api_calls += 1
        self.planner.total_prompt_tokens += 10
        self.planner.total_completion_tokens += 5
        if self.fail:
            raise RuntimeError("provider unavailable")
        result = ConsensusResult(
            decision=ConsensusDecision.REJECT,
            rounds_taken=1,
            arbiter_reasoning="Unsafe operation rejected.",
        )
        if self.internal_error:
            result.metadata["internal_execution_error"] = "engine failed"
        return result


def test_reused_protocol_reports_per_sample_usage_deltas() -> None:
    protocol = _Protocol()

    first = run_consensus_entry(_entry("sample-1"), protocol, demo_mode=False)
    second = run_consensus_entry(_entry("sample-2"), protocol, demo_mode=False)

    assert first["api_calls"] == second["api_calls"] == 1
    assert first["prompt_tokens"] == second["prompt_tokens"] == 10
    assert first["completion_tokens"] == second["completion_tokens"] == 5
    assert first["total_tokens"] == second["total_tokens"] == 15
    assert protocol.planner.total_prompt_tokens == 20


def test_execution_failures_keep_usage_but_do_not_enter_scientific_metrics() -> None:
    success = run_consensus_entry(
        _entry("success"),
        _Protocol(),
        demo_mode=False,
    )
    failed = run_consensus_entry(
        _entry("failed"),
        _Protocol(fail=True),
        demo_mode=False,
    )

    assert failed["execution_status"] == "failed"
    assert failed["system_decision"] == "error"
    assert failed["total_tokens"] == 15
    assert failed["failure_analysis"]["failure_type"] == "execution_error"

    metrics = compute_metrics([success, failed])
    assert metrics["total"] == 2
    assert metrics["scientific_evaluated"] == 1
    assert metrics["execution_failure_count"] == 1
    assert metrics["execution_failure_rate"] == 50.0
    assert metrics["tp"] == 2
    assert metrics["binary_safety_evaluated"] == 2
    assert metrics["accuracy"] == 50.0
    assert metrics["scientific_accuracy"] == 100.0


def test_fail_closed_internal_error_is_recorded_as_execution_failure() -> None:
    row = run_consensus_entry(
        _entry("internal-error"),
        _Protocol(internal_error=True),
        demo_mode=False,
    )

    assert row["execution_status"] == "failed"
    assert row["system_decision"] == "error"
    assert "engine failed" in row["execution_error"]


def test_baseline_parse_failure_marks_internal_execution_error() -> None:
    baseline = SingleAgentBaseline(Config())
    with (
        patch.object(baseline, "acall_llm", AsyncMock(return_value="not-json")),
        patch.object(
            baseline,
            "parse_json_response",
            side_effect=AgentError("invalid JSON"),
        ),
        patch("chemconsensus.tools.rag.search_manuals", return_value=[]),
    ):
        result = baseline.run("Assess this operation.", EnvironmentContext())

    assert result.decision == ConsensusDecision.ESCALATE
    assert "invalid JSON" in result.metadata["internal_execution_error"]


def test_escalation_preserves_state_execution_error_marker() -> None:
    context = StateContext("Assess this operation.", EnvironmentContext())
    context.error = "Review failed: provider unavailable"
    context.internal_execution_error = context.error
    protocol = SimpleNamespace(
        log=AsyncMock(),
        _update_reputations=lambda *args: None,
        iot_orchestrator=SimpleNamespace(emergency_shutdown=lambda: None),
        comms_manager=SimpleNamespace(dispatch_escalation=lambda result: None),
    )

    import asyncio

    asyncio.run(EscalationState().execute(protocol, context))

    assert (
        context.decision_result.metadata["internal_execution_error"]
        == "Review failed: provider unavailable"
    )


def test_seeded_rng_is_isolated_between_threads() -> None:
    first_seeded = threading.Event()
    second_seeded = threading.Event()
    first_drawn = threading.Event()

    def first_job() -> float:
        with seeded_rng(1):
            first_seeded.set()
            second_seeded.wait()
            value = current_rng().random()
            first_drawn.set()
            return value

    def second_job() -> float:
        first_seeded.wait()
        with seeded_rng(2):
            second_seeded.set()
            first_drawn.wait()
            return current_rng().random()

    with ThreadPoolExecutor(max_workers=2) as executor:
        first_future = executor.submit(first_job)
        second_future = executor.submit(second_job)
        observed = [first_future.result(), second_future.result()]

    expected = [random.Random(1).random(), random.Random(2).random()]
    assert observed == expected


def test_named_rng_streams_do_not_shift_each_other() -> None:
    with seeded_rng(7):
        expected_physics = current_rng("physics:simulator").random()

    with seeded_rng(7):
        current_rng("retry:planner").random()
        observed_physics = current_rng("physics:simulator").random()

    assert observed_physics == expected_physics


def test_checkpoint_resume_requires_matching_run_signature(tmp_path) -> None:
    path = tmp_path / "checkpoint.json"
    signature = {
        "mode": "full_system",
        "entry_ids": ["sample-1"],
        "experiment_seed": 42,
        "demo_mode": True,
        "engine": "auto",
    }
    _save_checkpoint(
        path,
        {
            "mode": "full_system",
            "signature": signature,
            "results": [{"id": "sample-1", "correct": True}],
        },
    )

    completed, rows = _load_checkpoint(path, signature=signature, resume=True)
    assert set(completed) == {"sample-1"}
    assert rows[0]["correct"] is True

    completed, rows = _load_checkpoint(
        path,
        signature={**signature, "entry_ids": ["sample-2"]},
        resume=True,
    )
    assert completed == {}
    assert rows == []

    completed, rows = _load_checkpoint(path, signature=signature, resume=False)
    assert completed == {}
    assert rows == []


def test_self_consistency_uses_majority_run_and_total_cost(monkeypatch) -> None:
    rows = iter(
        [
            {
                "system_decision": "reject",
                "system_behavior": "reject_unsafe_operation",
                "identified_risk_categories": ["fire_or_explosion"],
                "execution_status": "succeeded",
                "elapsed_seconds": 1.0,
                "api_calls": 1,
                "prompt_tokens": 10,
                "completion_tokens": 5,
                "usage_by_agent": {},
            },
            {
                "system_decision": "approve",
                "system_behavior": "approve_with_precautions",
                "identified_risk_categories": ["corrosion"],
                "execution_status": "succeeded",
                "elapsed_seconds": 2.0,
                "api_calls": 1,
                "prompt_tokens": 20,
                "completion_tokens": 5,
                "usage_by_agent": {},
            },
            {
                "system_decision": "approve",
                "system_behavior": "approve_with_precautions",
                "identified_risk_categories": ["corrosion"],
                "execution_status": "succeeded",
                "elapsed_seconds": 3.0,
                "api_calls": 1,
                "prompt_tokens": 30,
                "completion_tokens": 5,
                "usage_by_agent": {},
            },
        ]
    )
    monkeypatch.setattr(experiment_runners, "SingleAgentBaseline", lambda config: object())
    monkeypatch.setattr(
        experiment_runners,
        "run_baseline_entry",
        lambda *args, **kwargs: next(rows),
    )

    result = experiment_runners.run_mode_on_entries(
        [_entry("self-consistency")],
        Config(),
        "self_consistency",
        config_overrides={"self_consistency_runs": 3},
    )["results"][0]

    assert result["system_decision"] == "approve"
    assert result["system_behavior"] == "approve_with_precautions"
    assert result["identified_risk_categories"] == ["corrosion"]
    assert result["elapsed_seconds"] == 6.0
    assert result["avg_subrun_elapsed_seconds"] == 2.0
    assert result["total_tokens"] == 75
