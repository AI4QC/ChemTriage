"""Base types for the consensus state machine."""

from abc import ABC, abstractmethod
from enum import Enum, auto
from typing import Any, Optional, Protocol, runtime_checkable

from chemconsensus.models.schemas import ConsensusDecision, ConsensusResult


@runtime_checkable
class ProtocolServices(Protocol):
    """Typed interface for services that State classes need from the protocol.

    Replaces `protocol_context: Any` with an explicit contract. Any object
    satisfying this protocol (duck-typing) can be passed to State.execute().
    """

    config: Any
    demo_mode: bool
    safety_committee: list[Any]
    reputation_manager: Any
    decision_engine: Any
    iot_orchestrator: Any
    comms_manager: Any
    finance_manager: Any
    simulator: Any
    reagent_cache: Any

    async def log(self, message: str, style: str = "bold", event_type: str | None = None, payload: dict[str, Any] | None = None) -> None: ...
    def _mock_plan(self, instruction: str) -> Any: ...
    async def _cross_examine(self, reports: list[Any], plan: Any, environment: Any, simulation_trajectory: list[Any] | None = None, experimental_priors: dict[str, Any] | None = None) -> list[Any]: ...
    def _merge_safety_reports(self, reports: list[Any]) -> Any: ...
    def _apply_trust_weighted_arbitration(self, decision: Any, reasoning: str, alert_msg: str, merged_report: Any, physics_confidence: Any = None, assessment_evidence: Any = None) -> tuple[Any, str, str]: ...
    def _select_optimal_tier(self, safety_score: float) -> tuple[str, Any]: ...


class ConsensusState(Enum):
    IDLE = auto()
    PLANNING = auto()
    REVIEW = auto()
    ARBITRATION = auto()
    REVISION = auto()
    SUCCESS = auto()
    ESCALATION = auto()
    ABORTED = auto()


class StateContext:
    """Shared context maintained during the consensus lifecycle.

    Fields are grouped by lifecycle phase:
      Input       — immutable problem definition
      Planning    — synthesis plan and agent selection
      Review      — safety reports and physics evidence
      Decision    — arbiter output and final result
      Control     — round tracking and cost accounting
      Linter      — plan-validation feedback loop
    """

    def __init__(self, instruction: str, environment: Any, tier_model: str | None = None, tier_provider: Any | None = None):
        # ── Input ───────────────────────────────────────────────
        self.instruction = instruction
        self.environment = environment
        self.tier_model = tier_model
        self.tier_provider = tier_provider

        # ── Planning ────────────────────────────────────────────
        self.plan: Optional[Any] = None
        self.active_agents: Optional[Any] = None
        self.calibration: Optional[dict[str, Any]] = None
        self.reagent_cache: Optional[Any] = None

        # ── Review ──────────────────────────────────────────────
        self.trajectory: list[dict[str, Any]] = []
        self.experimental_priors: dict[str, Any] | None = None
        self.reports: list[Any] = []
        self.combined_report: Optional[Any] = None
        self.physics_confidence: Optional[Any] = None
        self.sif_score: float = 0.0

        # ── Decision ────────────────────────────────────────────
        self.decision_result: Optional[ConsensusResult] = ConsensusResult(
            decision=ConsensusDecision.ESCALATE,
            rounds_taken=1,
            arbiter_reasoning="Consensus process initialized.",
            human_alert_message="Consensus loop started but no decision rendered yet."
        )
        # Set to True only by _handle_max_rounds_exceeded / ArbitrationState when
        # a complete ConsensusResult (with safety_reports) has been built.
        # EscalationState checks this before deciding whether to overwrite.
        self.decision_is_final: bool = False
        self.error: Optional[str] = None
        self.internal_execution_error: Optional[str] = None

        # ── Control ─────────────────────────────────────────────
        self.round_num: int = 1
        self.history: list[Any] = []
        self.actual_cost_usd: float = 0.0
        self.plan_history_hashes: set[str] = set()
        self.workflow_mode: str | None = getattr(environment, "workflow_mode", None)
        self.dataset_category: str | None = getattr(environment, "dataset_category", None)
        self.revision_trace: list[dict[str, Any]] = []
        self.goal_planning_trace: list[dict[str, Any]] = []

        # ── Linter ──────────────────────────────────────────────
        self.linter_error: Optional[str] = None
        self.linter_routing_flags: list[str] = []

        # ── Auto-Compact ───────────────────────────────────────
        self.round_digests: list[Any] = []

        # ── Async Task Engine ──────────────────────────────────
        # Persisted across rounds so long-running I/O tasks (PubChem
        # crawls, literature mining) can be submitted in one round
        # and collected in a later round.
        self.task_engine: Optional[Any] = None

        # ── Live Dashboard (P1-B) ─────────────────────────────
        # Optional real-time Rich Live dashboard for observability.
        # Set by ConsensusEngine when config.live_dashboard_enabled.
        self.dashboard: Optional[Any] = None

        # ── Persistent REPL (P3-B) ───────────────────────────
        # REPLManager for long-lived Python sessions (RDKit caching, etc.)
        # Initialized by ConsensusEngine, shutdown in finally block.
        self.repl_manager: Optional[Any] = None

        # ── Tool Approval Gate (P2-A) ────────────────────────
        # Pre-execution safety gate for tools.
        self.approval_gate: Optional[Any] = None

        # ── Agent Summariser ─────────────────────────────────
        # Periodic 3-5 word status labels for dashboard display.
        self.agent_summariser: Optional[Any] = None


class BaseState(ABC):
    """Abstract base for all consensus states."""

    @abstractmethod
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        """Execute the logic for this state and return the next state."""
        raise NotImplementedError
