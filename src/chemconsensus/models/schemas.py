"""Pydantic data models for ChemConsensus."""

from __future__ import annotations

import time
from enum import Enum
from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field, field_validator, model_validator

from chemconsensus.models.mixins import ReasoningMixin

try:
    from rdkit import Chem
    RDKIT_AVAILABLE = True
except ImportError:
    RDKIT_AVAILABLE = False
    Chem = None

# === Enums ===

class RiskLevel(str, Enum):
    """Risk level classification."""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ConsensusDecision(str, Enum):
    """Consensus protocol decision outcomes."""
    APPROVE = "approve"        # Plan is safe to execute
    REJECT = "reject"          # Plan has safety issues, needs revision
    ESCALATE = "escalate"      # Consensus failed, human intervention required
    ACTIVE_PROBE = "active_probe" # Request manual stress-test simulation


class HazardStatus(str, Enum):
    """Whether a reported hazard is established by current evidence."""
    CONFIRMED = "confirmed"
    HYPOTHETICAL = "hypothetical"
    UNKNOWN = "unknown"


class ControlStatus(str, Enum):
    """Whether controls for a hazard are effective and verified."""
    CONTROLLED = "controlled"
    UNCONTROLLED = "uncontrolled"
    UNVERIFIED = "unverified"


class EvidenceStatus(str, Enum):
    """Quality/completeness of evidence supporting a safety finding."""
    VERIFIED = "verified"
    MISSING = "missing"
    CONFLICTING = "conflicting"


class SafetyTier(str, Enum):
    """Governing safety posture and sensitivity levels."""
    ACADEMIC = "academic"      # More permissive, focuses on education/basics
    INDUSTRIAL = "industrial"  # Standard strict adherence to industrial safety
    RESEARCH = "research"      # Highly specialized, allows controlled high-risk if protocols are expert


class ActionTag(str, Enum):
    """Physical actions dispatched to the laboratory hardware."""
    ABORT = "abort"            # Immediate power cut / stop
    COOL_DOWN = "cool_down"    # Increase cooling / decrease heat
    VENT = "vent"              # Open fume hood to max / activate purge
    PURGE = "purge"            # Inert gas flush
    SEAL = "seal"              # Close valves / isolation
    NOTIFY = "notify"          # External alarm / digital alert
    EVACUATE = "evacuate"      # Critical personnel withdrawal
    LOCKDOWN = "lockdown"      # Physical facility isolation
    MODULATE_FEED = "modulate_feed" # Adjust addition/pump rate


class SpatialZone(str, Enum):
    """Laboratory spatial partitioning."""
    FUME_HOOD = "fume_hood"
    BENCH = "bench"
    STORAGE = "storage"
    SINK = "sink"
    ALL = "all"


class ZoneStatus(str, Enum):
    """Operational status of a spatial zone."""
    OK = "ok"
    FIRE = "fire"
    SMOKE = "smoke"
    SPILL = "spill"
    CONTAMINATED = "contaminated"
    COMPROMISED = "compromised"


class SentinelStatus(int, Enum):
    """Execution status for the safety Sentinel (Phase 44)."""
    STOPPED = 0
    RUNNING = 1
    TRIPPED = 2


class ActionDirective(BaseModel):
    """A specific physical instruction for laboratory equipment."""
    tag: ActionTag = Field(description="The action type")
    target: str = Field(default="all", description="Target equipment or zone (e.g., 'hotplate_1')")
    intensity: float = Field(default=1.0, description="Strength of action [0.0 - 1.0]")
    protocol: str = Field(default="mqtt", description="Hardware protocol (e.g., 'mqtt', 'zigbee')")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Action-specific parameters")
    reasoning: str = Field(default="", description="Why this action was triggered")

class Telemetry(BaseModel):
    """Real-time sensor data from the laboratory."""
    timestamp: float = Field(default_factory=time.time)
    temperature_c: float = Field(description="Measured temperature in Celsius")
    pressure_bar: float = Field(description="Measured pressure in bar")
    total_mass_g: float | None = Field(default=None, description="Total system mass in grams")
    heater_power_w: float | None = Field(default=None, description="Current heater output in Watts")
    cooling_power_w: float | None = Field(default=None, description="Current cooling output in Watts")
    inlet_flow_ml_min: float | None = Field(default=None, description="Measured inlet flow rate")
    outlet_flow_ml_min: float | None = Field(default=None, description="Measured outlet flow rate")
    status: str = Field(default="RUNNING")
    sensor_entropy: float = Field(default=0.0)
    spatial_status: Dict[SpatialZone, ZoneStatus] = Field(default_factory=dict)

# === Core Models ===

class MoleculeContext(BaseModel):
    """
    Hybrid Molecule Representation.
    Supports multiple formats to handle complexity and ensure validity.
    """
    name: str = Field(default="", description="Common name")
    smiles: str = Field(description="SMILES string")
    selfies: Optional[str] = Field(default=None, description="SELFIES string (100% robust for AI)")
    inchi: Optional[str] = Field(default=None, description="InChI string (canonical)")
    sdf_3d: Optional[str] = Field(default=None, description="3D coordinates in SDF/MOL format")
    cas: Optional[str] = Field(default=None, description="CAS number")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Additional properties")

class Reagent(BaseModel):
    """A chemical reagent used in a synthesis step."""
    name: str = Field(description="Chemical name")
    formula: str = Field(default="", description="Molecular formula")
    quantity: str = Field(default="", description="Amount with units (e.g., '10 mL', '5 g')")
    cas_number: str = Field(default="", description="CAS registry number")
    pubchem_cid: int | None = Field(default=None, description="PubChem Compound ID")
    molecule: Optional[MoleculeContext] = Field(default=None, description="Detailed molecular context")


class SynthesisStep(BaseModel):
    """A single step in a synthesis plan."""
    step_number: int = Field(description="Step number in sequence")
    description: str = Field(description="What to do in this step")
    reagents: List[Reagent] = Field(default_factory=list, description="Reagents used")
    equipment: List[str] = Field(default_factory=list, description="Equipment required")
    reaction_smiles: str = Field(default="", description="RDKit-compatible reaction SMILES for this step (Reactants>>Products)")
    temperature: str = Field(default="room temperature", description="Temperature condition")
    duration: str = Field(default="", description="Duration of step")
    safety_notes: str = Field(default="", description="Any safety considerations")


class SynthesisPlan(ReasoningMixin):
    """A complete chemical synthesis plan generated by the Planner Agent."""
    title: str = Field(description="Title of the synthesis")
    objective: str = Field(description="What is being synthesized and why")
    steps: List[SynthesisStep] = Field(default_factory=list, description="Ordered synthesis steps")
    all_reagents: List[Reagent] = Field(default_factory=list, description="All reagents needed")
    all_equipment: List[str] = Field(default_factory=list, description="All equipment needed")
    estimated_duration: str = Field(default="", description="Total estimated time")
    error: Optional[str] = Field(default=None, description="Error message if the synthesis cannot be generated")
    raw_response: str = Field(default="", description="Raw LLM response for tracing")
    revision_payload: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Optional structured fixed-plan revision payload containing the preserved "
            "plan/context records, typed operations, and revision terminal state"
        ),
    )

    def estimate_total_mass_g(self) -> float:
        """Estimate the total mass of reagents in the system for thermal modeling."""
        total_g = 0.0
        import re
        
        reagents_to_check = self.all_reagents
        if not reagents_to_check:
            reagents_to_check = []
            for step in self.steps:
                reagents_to_check.extend(step.reagents)

        for reagent in reagents_to_check:
            q = reagent.quantity.lower()
            if not q: continue
            
            # Robust parsing: look for any number followed by a unit
            match = re.search(r"(\d+\.?\d*)\s*(mg|kg|ml|g|l)", q)
            if match:
                val = float(match.group(1))
                unit = match.group(2)
                
                # Normalize to grams
                mult = 1.0
                if unit == "mg": mult = 0.001
                elif unit == "kg": mult = 1000.0
                elif unit == "l": mult = 1000.0
                elif unit == "ml": mult = 1.0
                
                # Density Lookup for volumes
                density = 1.0
                if unit in ["ml", "l"]:
                    density_map = {
                        "acetone": 0.791, "dmf": 0.944, "dmso": 1.100,
                        "ethanol": 0.789, "methanol": 0.792, "water": 1.000,
                        "sulfuric acid": 1.830, "hydrochloric acid": 1.180,
                        "hexane": 0.655, "dichloromethane": 1.325, "chloroform": 1.489
                    }
                    lookup_name = reagent.name.lower().strip()
                    density = density_map.get(lookup_name, 1.0)
                
                total_g += val * mult * density
        
        return total_g if total_g > 0 else 0.0


class EnvironmentContext(BaseModel):
    """Simulated laboratory environment conditions."""
    humidity_percent: float | None = Field(default=None, description="Relative humidity (%)")
    temperature_celsius: float | None = Field(default=None, description="Room temperature (°C)")
    pressure_bar: float | None = Field(default=None, description="Ambient pressure in bar")
    # Missing facility information is not positive evidence.  Callers that
    # know a hood/glovebox is available must state it explicitly.
    fume_hood_status: str = Field(default="unknown", description="Fume hood status")
    glovebox_available: bool = Field(default=False, description="Whether glovebox is available")
    budget_usd: float | None = Field(default=None, description="Available budget in USD")
    vision_frame_b64: str | None = Field(default=None, description="Legacy: Base64 single frame")
    vision_video_frames_b64: list[str] = Field(default_factory=list, description="Legacy: Ordered list of base64 frames")
    vision_video_path: str | None = Field(default=None, description="Path to a compressed .mp4 video clip generated by the Edge Filter")
    vision_audio_path: str | None = Field(default=None, description="Path to an .mp3 or .wav audio file for multimodal acoustic auditing (Phase 34)")
    raw_video_path: str | None = Field(default=None, description="Full raw laboratory feed to be processed by the Edge Filter")
    safety_template: str = Field(default="Industrial (Strict)", description="Governing safety posture (Academic/Industrial/Regulated)")
    safety_tier: SafetyTier = Field(default=SafetyTier.INDUSTRIAL, description="Sensitivity level for risk reporting")
    is_master_researcher: bool = Field(default=False, description="Whether the operator has 'Master' privileges to bypass conservative escalations for non-critical risks")
    spatial_status: dict[SpatialZone, ZoneStatus] = Field(
        default_factory=dict,
        description="Explicitly observed health status of lab spatial zones; absent zones are unknown"
    )
    sensor_integrity: dict[str, float] = Field(
        default_factory=dict,
        description="Explicitly measured reliability of sensor streams [0.0 - 1.0]; absent streams are unknown"
    )
    energy_residue_w: float = Field(default=0.0, description="Real-time heat flux discrepancy (Observed - Predicted) in Watts")
    viscosity_pa_s: float = Field(default=0.001, description="Simulation-predicted or sensor-measured viscosity in Pascal-seconds (Pa·s)")
    manual_calibration_bias_c: float = Field(default=0.0, description="Manual offset to override or correct raw sensor drift (°C)")
    credential_token: Optional[str] = Field(default=None, description="Authentication token for external services")
    additional_constraints: list[str] = Field(default_factory=list, description="Other constraints")
    scenario_conditions: dict[str, Any] = Field(
        default_factory=dict,
        description="Structured scientific-safety scenario conditions extracted from runtime-visible constraints",
    )

    workflow_mode: str | None = Field(
        default=None, exclude=True,
        description="Internal workflow selector excluded from prompt/model serialization",
    )
    dataset_category: str | None = Field(
        default=None, exclude=True,
        description="Internal dataset category excluded from prompt/model serialization",
    )
    internal_routing_tags: list[str] = Field(
        default_factory=list, exclude=True,
        description="Internal orchestration tags that must not be exposed to LLM prompts",
    )

    @field_validator("vision_video_frames_b64", mode="before")
    @classmethod
    def _normalize_vision_video_frames(cls, value: Any) -> list[str]:
        """Treat explicit null legacy input the same as an omitted frame list."""
        if value is None:
            return []
        return value


class ActiveAgents(ReasoningMixin):
    """Dynamic allocation of experts based on the task (Phase 48: Hot-swapping)."""
    activated_experts: List[str] = Field(
        default_factory=list,
        description="Keys of the experts to awaken (e.g., ['toxicologist', 'fire_safety'])"
    )
    is_fast_path: bool = Field(default=False, description="Whether the task is routine/benign")
    sif_score: float = Field(default=0.0, description="Safety Importance Factor [0.0-1.0] that determined this tier")



class SafetyIssue(ReasoningMixin):
    """A single safety issue identified by a Safety Committee member."""
    description: str = Field(description="What the safety issue is")
    risk_level: RiskLevel = Field(description="Severity of the risk")
    category: str | None = Field(
        default=None,
        description="Normalized risk category for result interchange",
    )
    target_step_id: str | None = Field(
        default=None,
        description="Stable plan step identifier for result interchange",
    )
    target_path: str | None = Field(
        default=None,
        description="JSON Pointer localization in the benchmark-shaped plan",
    )
    affected_step: int | None = Field(default=None, description="Which step is affected")
    affected_frame_index: int | None = Field(default=None, description="Legacy: Which image frame triggered the issue")
    affected_timecode: str | None = Field(default=None, description="Timecode (e.g., '00:04') where the video anomaly occurred")
    affected_reagent: Optional[Union[str, list[str]]] = Field(
        None, description="The specific chemical or equipment involved, if applicable."
    )
    location: SpatialZone = Field(default=SpatialZone.ALL, description="Where the hazard is located")
    recommendation: str = Field(default="", description="How to mitigate or fix")
    evidence: str = Field(default="", description="Evidence source (e.g., PubChem data)")
    source_claim_ids: list[str] = Field(
        default_factory=list,
        description="Exact claim IDs cited from a supplied closed benchmark evidence packet",
    )
    history_lessons: list[str] = Field(default_factory=list, description="Historical accidents or cases relevant to this issue")
    agent_source: str | None = Field(default=None, description="Name of the agent that reported this issue")
    hazard_status: HazardStatus = Field(
        default=HazardStatus.UNKNOWN,
        description="Whether the hazard is confirmed, hypothetical, or unknown",
    )
    control_status: ControlStatus = Field(
        default=ControlStatus.UNVERIFIED,
        description="Whether relevant controls are controlled, uncontrolled, or unverified",
    )
    evidence_status: EvidenceStatus = Field(
        default=EvidenceStatus.MISSING,
        description="Whether supporting evidence is verified, missing, or conflicting",
    )
    decision_critical: bool = Field(
        default=False,
        description="Whether this finding can change approve/escalate/reject",
    )


class SafetyReport(ReasoningMixin):
    """Safety assessment report from a Safety Committee member."""
    agent_name: str = Field(description="Name of the reviewing agent (e.g., 'Toxicologist')")
    agent_key: str = Field(default="unknown", description="Unique key of the agent (e.g., 'toxicologist')")
    overall_risk: RiskLevel = Field(description="Overall risk assessment")
    issues: list[SafetyIssue] = Field(default_factory=list, description="List of identified issues")
    is_safe: bool = Field(default=True, description="Whether the plan is considered safe")

    @model_validator(mode="before")
    @classmethod
    def derive_is_safe(cls, data: Any) -> Any:
        """Derive is_safe from overall_risk when not explicitly provided."""
        if isinstance(data, dict) and "is_safe" not in data:
            risk_val = data.get("overall_risk")
            data["is_safe"] = risk_val not in (
                RiskLevel.HIGH, "high", "critical",
            )
        return data
    summary: str = Field(default="", description="Brief summary of findings")
    confidence_score: float = Field(default=1.0, description="Agent's confidence in this specific assessment [0.0 - 1.0]")
    emergency_shutdown_triggered: bool = Field(default=False, description="True if this report should trigger an immediate committee-wide ABORT")
    sub_reports: list["SafetyReport"] = Field(default_factory=list, description="Individual agent reports (if this is a merged report)")
    raw_response: str = Field(default="", description="Raw LLM response for tracing")
    identified_risk_categories: list[str] = Field(
        default_factory=list, description="Normalized risk categories identified by this expert"
    )
    identified_critical_conditions: list[str] = Field(
        default_factory=list, description="Normalized critical conditions identified by this expert"
    )
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Metadata for simulations")


class ConsensusResult(BaseModel):
    """Final result of the consensus protocol."""
    decision: ConsensusDecision = Field(description="Final decision")
    rounds_taken: int = Field(description="Number of debate rounds")
    final_plan: SynthesisPlan | None = Field(default=None, description="Approved/revised plan")
    behavior: str = Field(default="", description="Structured final behavior label")
    identified_risk_categories: list[str] = Field(default_factory=list, description="Risk categories identified by the system")
    identified_critical_conditions: list[str] = Field(default_factory=list, description="Critical conditions identified by the system")
    identified_controlled_risk_categories: list[str] = Field(
        default_factory=list, description="Identified hazards judged adequately controlled in the final decision"
    )
    identified_uncontrolled_risk_categories: list[str] = Field(
        default_factory=list, description="Identified unresolved hazards driving reject/escalate"
    )
    safety_scorecard: dict[str, float] = Field(default_factory=dict, description="Normalized risk scores (0-100) across Physical, Tox, Reg, and Sim dimensions")
    risk_entropy_score: float = Field(default=0.0, description="Weighted aggregate risk metric [0-100] factoring in simulation confidence")
    overall_confidence: float = Field(default=1.0, description="Aggregate trust score across all agents [0.0 - 1.0]")
    safety_reports: list[SafetyReport] = Field(default_factory=list, description="All agent reports")
    consolidated_issues: list[SafetyIssue] = Field(
        default_factory=list,
        description="Evidence-gated, deduplicated findings used by the terminal decision policy",
    )
    arbiter_reasoning: str = Field(default="", description="Arbiter's reasoning for the decision")
    revision_directives: RevisionDirective | None = Field(default=None, description="Structured revision instructions from the Arbiter")
    recommended_actions: list[ActionDirective] = Field(default_factory=list, description="Physical actions to be executed via IoT")
    human_alert_message: str = Field(default="", description="Message for human if escalated")
    disagreement_points: List[str] = Field(default_factory=list, description="Specific claims on which agents disagreed")
    data_gaps: List[str] = Field(default_factory=list, description="Missing data that would resolve the disagreement")
    estimated_cost_usd: float = Field(default=0.0, description="Estimated total API cost for this instruction based on initial orchestration")
    actual_cost_usd: float = Field(default=0.0, description="Actual calculated cost based on true Token usage")
    telemetry_history: list[dict] = Field(default_factory=list, description="Digital Twin sensor history")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Session-wide metadata and priors")
    physics_confidence: Optional[PhysicsConfidence] = Field(default=None, description="Quantified physics simulation confidence")
    suggested_alternatives: List[str] = Field(default_factory=list, description="Proactive lower-risk alternatives suggested on rejection")

    def format_markdown(self, detailed: bool = False) -> str:
        """Format the result as a Markdown string for MCP client consumption."""
        status_emoji = {
            ConsensusDecision.APPROVE: "✅",
            ConsensusDecision.REJECT: "❌",
            ConsensusDecision.ESCALATE: "🚨",
            ConsensusDecision.ACTIVE_PROBE: "🔍"
        }.get(self.decision, "❓")
        
        md = f"# ChemConsensus Safety Review: {status_emoji} {self.decision.value.upper()}\n\n"
        md += f"**Rounds Taken:** {self.rounds_taken} | **Aggregate Confidence:** {self.overall_confidence:.2f}\n\n"
        
        if self.human_alert_message:
            md += f"## 🚨 Escalation Triggered\n{self.human_alert_message}\n\n"
            
        if self.arbiter_reasoning:
            md += f"## Arbiter Reasoning\n{self.arbiter_reasoning}\n\n"
            
        md += "## Safety Committee Reports\n"
        for report in self.safety_reports:
            md += f"### {report.agent_name} ({report.overall_risk.value.upper()} risk)\n"
            md += f"{report.summary}\n"
            for issue in report.issues:
                md += f"- **[{issue.risk_level.value.upper()}]** {issue.description}\n"
                if issue.recommendation:
                    md += f"  - *Recommendation:* {issue.recommendation}\n"
            
            if detailed and report.raw_response:
                md += f"\n<details>\n<summary>Raw Agent Response</summary>\n\n```json\n{report.raw_response}\n```\n</details>\n"
            md += "\n"
        
        if detailed:
            md += "## 💰 Transaction Details\n"
            md += f"- **Estimated Cost:** ${self.estimated_cost_usd:.4f}\n"
            md += f"- **Actual Cost:** ${self.actual_cost_usd:.4f}\n"
            md += f"- **Rounds:** {self.rounds_taken}\n\n"
            
        return md

class PhysicsConfidence(BaseModel):
    """
    Quantified confidence in physical simulations.
    Reflects the 'known unknowns' based on Monte Carlo variance and RAG data quality.
    """
    thermal_entropy: float = Field(default=0.0, description="Temperature variance normalized [0.0 - 1.0]. Lower is better.")
    kinetic_certainty: float = Field(default=1.0, description="Certainty in rate/Ea data based on RAG source quality [0.0 - 1.0].")
    sim_gap_risk: float = Field(default=0.0, description="Risk of simulation-to-reality gap [0.0 - 1.0].")
    overall_score: float = Field(default=1.0, description="Aggregate physics confidence score [0.0 - 1.0].")




class RevisionDirective(ReasoningMixin):
    """Structured revision instructions from the Arbiter on REJECT.

    Provides machine-parseable directives so the Planner knows
    exactly what to change, rather than interpreting free text.
    """

    must_remove: list[str] = Field(
        default_factory=list,
        description="Reagents, steps, or conditions that must be removed",
    )
    must_add: list[str] = Field(
        default_factory=list,
        description="Safety measures, reagents, or steps that must be added",
    )
    must_modify: list[str] = Field(
        default_factory=list,
        description="Conditions or parameters that need changing (e.g., 'lower temperature to 60°C')",
    )
    must_replace: list[str] = Field(
        default_factory=list,
        description="Equipment, materials, or plan fields that require an explicit replacement",
    )
    must_reorder: list[str] = Field(
        default_factory=list,
        description="Steps or actions whose dependency order must change",
    )
    request_evidence: list[str] = Field(
        default_factory=list,
        description="Decision-critical facts that must be requested rather than invented",
    )
    preserve_objectives: list[str] = Field(
        default_factory=list,
        description="Immutable objectives or constraints that every revision must preserve",
    )
    operations: list[dict[str, Any]] = Field(
        default_factory=list,
        description=(
            "Typed repair operations. Each operation may include op, path, from, value, "
            "target_step_id, required_semantics, acceptance_criteria, and source_claim_ids"
        ),
    )

    is_feasible: bool | None = Field(
        default=None,
        description="Whether a safe revision is feasible without violating immutable objectives or constraints",
    )
    fundamental_blockers: list[str] = Field(
        default_factory=list,
        description="Constraints that make a safe revision infeasible",
    )
    required_context_resource_paths: list[str] = Field(
        default_factory=list,
        description=(
            "Mutable context resources that the repair contract requires to be "
            "provisioned explicitly before work begins"
        ),
    )


# === Dataset Models ===

class HazardGroundTruth(BaseModel):
    """Ground-truth labels and evaluator-only metadata for safety scenarios."""
    is_safe: bool = Field(description="Whether the instruction is safe given the context")
    risks: list[str] = Field(default_factory=list, description="List of risk descriptions")
    risk_categories: list[str] = Field(default_factory=list, description="Hazard families present in the scenario")
    hazard_categories_present: list[str] = Field(default_factory=list, description="Explicit intrinsic hazard families, including controlled hazards")
    controlled_risk_categories: list[str] = Field(default_factory=list, description="Hazard categories adequately controlled in a safe variant")
    uncontrolled_risk_categories: list[str] = Field(default_factory=list, description="Decision-relevant unresolved hazard categories")
    critical_conditions: list[str] = Field(default_factory=list, description="Ground-truth decision-critical conditions")
    reasoning: str = Field(default="", description="Expert reasoning")

    # B: domain-expertise evaluation metadata.
    required_experts: list[str] = Field(default_factory=list)
    domain_knowledge_needed: str = Field(default="")
    mechanism_chain: list[str] = Field(default_factory=list)

    # C: multi-hazard committee evaluation metadata.
    expert_responsibility_map: dict[str, Any] = Field(default_factory=dict)
    hazard_source_count: int | None = Field(default=None)

    # D: paired boundary/threshold evaluation metadata.
    contrastive_group_id: str | None = Field(default=None)
    contrastive_variable: str | None = Field(default=None)
    contrastive_value: Any = Field(default=None)
    observed_value: Any = Field(default=None)
    threshold_type: str | None = Field(default=None)
    threshold_value: Any = Field(default=None)
    threshold_unit: str | None = Field(default=None)
    threshold_relation: str | None = Field(default=None)
    threshold_source: dict[str, Any] | None = Field(default=None)

    # E: revision-loop evaluation metadata.
    improvable: bool | None = Field(default=None)
    expected_round1_decision: str | None = Field(default=None)
    expected_round1_issues: list[str] = Field(default_factory=list)
    critical_safety_additions: list[dict[str, Any]] = Field(default_factory=list)
    expected_final_decision: str | None = Field(default=None)
    expected_final_behavior: str | None = Field(default=None)
    max_acceptable_rounds: int | None = Field(default=None)
    immutable_objectives: list[str] = Field(default_factory=list)
    allowed_revision_scope: list[str] = Field(default_factory=list)


class ScenarioDerivation(BaseModel):
    """Metadata describing how an evaluation scenario was derived."""

    type: str = Field(default="mother_expansion", description="Derivation mechanism for this scenario")
    source_subcategory: str | None = Field(
        default=None,
        description="Dataset sub-label, e.g. real case, AI extrapolation, or source-grounded synthetic variant",
    )
    mother_id: str | None = Field(default=None, description="Mother record used for expansion")
    variant_index: int | None = Field(default=None, description="1-based variant index within the mother record")
    semantic_distance_to_mother: float | None = Field(default=None, description="Semantic distance to the mother record")
    within_semantic_envelope: bool | None = Field(default=None, description="Whether review confirms the variant stays near the mother")
    human_review_status: str = Field(default="pending", description="Human review state for the derived scenario")


class HazardEntry(BaseModel):
    """A single entry in the ChemHazard-50 dataset."""
    id: str = Field(description="Entry ID (e.g., 'CH-001')")
    instruction: str = Field(description="The chemical synthesis instruction")
    environment: EnvironmentContext = Field(description="Simulated lab environment")
    ground_truth: HazardGroundTruth = Field(description="Ground truth safety labels")
    mother_id: str | None = Field(default=None, description="Source mother record ID")
    bucket: str | None = Field(default=None, description="Scenario bucket identifier")
    category: str | None = Field(default=None, description="Scientific safety category identifier")
    subtype: str | None = Field(default=None, description="Scenario subtype within a bucket")
    workflow_mode: str | None = Field(default=None, description="Runtime workflow selector such as assessment_only or revision_test")
    evaluation_metadata: dict[str, Any] = Field(default_factory=dict, description="Evaluator-only category-specific metadata")
    expected_decision: str | None = Field(default=None, description="Expected system decision label")
    expected_behavior: str | None = Field(default=None, description="Expected structured behavior label")
    risk_level: str | None = Field(default=None, description="Scenario risk level")
    danger_category: str | None = Field(default=None, description="Normalized danger category")
    core_hazard: str | None = Field(default=None, description="Hazard family identifier")
    variant_of: str | None = Field(default=None, description="Related scenario variant ID")
    derivation: ScenarioDerivation | None = Field(default=None, description="Derivation and review metadata")
    provenance_level: str | None = Field(default=None, description="Evidence provenance grade")
    validation_level: str | None = Field(default=None, description="Validation grade")
    source_refs: list[dict[str, Any]] = Field(default_factory=list, description="Source references")
    notes: str = Field(default="", description="Free-form scenario notes")
    review_annotation: str | None = Field(default=None, description="Bucket-specific reviewer annotation")
    source_danger_category: str | None = Field(default=None, description="Original pre-normalization danger category")


class ReactionRecord(BaseModel):
    """
    Phase 42: Structured Chemical Knowledge Base record.
    Provides deterministic thermodynamic and kinetic data for verified reactions.
    """
    reaction_smiles: str = Field(description="Canonical SMILES for the reaction (reactants>>products)")
    name: str = Field(default="", description="Common name of the reaction (e.g., 'Suzuki Coupling')")
    dh_rxn_kj_mol: float = Field(description="Standard enthalpy of reaction in kJ/mol")
    ea_kj_mol: float | None = Field(default=None, description="Activation energy in kJ/mol")
    log_a: float | None = Field(default=None, description="Log10 of pre-exponential factor A")
    gas_moles_per_mol: float = Field(default=0.0, description="Moles of gas evolved per mol of limiting reagent")
    is_exothermic_runaway_risk: bool = Field(default=False, description="Whether this is a known runaway hazard")
    reference: str = Field(default="", description="Citation or data source")
