from typing import Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator


class LLMConfig(BaseModel):
    """Configuration for an LLM agent."""
    provider: str = Field(..., description="LLM provider name (e.g., openai, anthropic)")
    model: str = Field(..., description="Model name")
    temperature: float = Field(0.7, ge=0.0, le=2.0)
    api_key: Optional[str] = None
    base_url: Optional[str] = None


class LabConfig(BaseModel):
    """Configuration for laboratory environment."""
    humidity_percent: float = Field(45.0, ge=0.0, le=100.0)
    temperature_celsius: float = Field(25.0, ge=-273.15)
    budget_usd: float = Field(1000.0, ge=0.0)
    fume_hood_status: str = Field("operational")
    glovebox_available: bool = True


class PhysicsConfig(BaseModel):
    """Configuration for the physics engine."""
    ambient_temp_c: float = 25.0
    u_val_baseline: float = 5.0
    max_allowed_exotherm_c: float = 80.0
    thermal_mass_water_equiv: float = 4184.0
    lab_grams_max: float = 500.0
    lab_joules_max: float = 100000.0
    micro_grams: float = 1.0
    micro_joules: float = 10.0
    # Added for Governance Alignment
    kelvin_offset: float = 273.15
    standard_pressure_bar: float = 1.0
    molar_gas_constant_r: float = 0.08314


class SimulationConfig(BaseModel):
    """Deep configuration for physics simulation engines."""
    # xTB Parameters
    xtb_expected_energy_slope: float = 0.5
    xtb_expected_energy_mass_ref: float = 100.0
    xtb_stability_base: float = 0.9
    xtb_stability_penalty_coeff: float = 0.5
    xtb_min_stability: float = 0.1
    xtb_timeout_s: float = 30.0
    
    # MMFF / Conformer Parameters
    conformer_num_confs: int = 10
    conformer_seed: int = 42
    conformer_prune_thresh: float = 0.1
    mmff_max_energy_fallback: float = 100.0
    mmff_strain_base_energy: float = 0.0
    mmff_strain_div: float = 50.0
    mmff_max_strain_penalty: float = 0.5
    ring_3_penalty: float = 0.3
    ring_4_penalty: float = 0.1
    hetero_ratio_threshold: float = 0.4
    hetero_ratio_penalty: float = 0.2
    high_energy_motif_penalties: Dict[str, float] = Field(default_factory=dict)
    
    # Heuristic Parameters
    heuristic_min_atoms_for_penalty: int = 2
    heuristic_hetero_ratio_penalty_coeff: float = 0.2
    heuristic_high_energy_smarts: List[str] = Field(default_factory=list)
    heuristic_smarts_penalty: float = 0.5
    heuristic_base_enthalpy_kj_mol: float = -50.0
    heuristic_high_energy_keywords: List[str] = Field(default_factory=list)
    heuristic_keyword_penalty_kj_mol: float = -100.0


class AgentThresholds(BaseModel):
    """Thresholds and parameters for specific agents."""
    model_config = ConfigDict(extra="allow")

    toxicologist_temperature: float = 0.2
    chemical_engineer_temperature: float = 0.0
    expedited_review_max_steps: int = 5
    committee_weights: Dict[str, float] = Field(default_factory=lambda: {"toxicologist": 1.5, "default": 1.0})
    default_budget_usd: float = 1.0
    cost_precision: int = 4
    # Chemical Engineer thresholds (from governance.yaml)
    stability_detection_threshold: float = 0.3
    rheo_risk_threshold_pa_s: float = 0.1
    anomaly_threshold_w: float = 5.0
    # SIF thresholds
    sif_critical_threshold: float = 0.85
    sif_high_threshold: float = 0.7
    # Governance Alignment
    veto_score_physics: float = 85.0
    veto_score_redteam: float = 90.0
    veto_score_synergy: float = 90.0


class ReputationConfig(BaseModel):
    """Configuration for agent reputation and rewards."""
    increment_alignment: float = 5.0
    increment_good_catch: float = 10.0
    penalty_alarmist: float = 2.0
    penalty_miss: float = 8.0
    min_score: float = 0.0
    max_score: float = 200.0
    initial_reputation: float = 100.0
    slug_length: int = 8


class SurrogateConfig(BaseModel):
    """Parameters for the ML surrogate model fallback."""
    base_energy_coeff: float = -0.58
    complexity_penalty_coeff: float = -2.5
    hartree_to_kj_mol: float = 2625.5


class RecalibrationConfig(BaseModel):
    """Parameters for physics-aware sensor recalibration."""
    u_baseline: float = 15.0
    learning_rate: float = 0.05
    adjustment_log_threshold: float = 0.5
    error_divergence_threshold: float = 10.0
    u_min: float = 1.0
    u_max: float = 100.0
    cp_default: float = 4.184


class BoilingPointConfig(BaseModel):
    """Parameters for heuristic boiling point estimation and solvent data."""
    boiling_point_mass_slope: float = 0.8
    boiling_point_hetero_bonus: float = 5.0
    boiling_points_known: Dict[str, float] = Field(default_factory=lambda: {
        "water": 100.0, "ether": 34.6, "ethanol": 78.3, "acetone": 56.1, "dcm": 39.6
    })


class KineticsConfig(BaseModel):
    """Parameters for Arrhenius kinetics and auto-acceleration effects."""
    auto_acceleration_cap: float = 5.0
    viscosity_power_law_index: float = 0.14
    mixing_efficiency_penalty: float = 0.5
    neutralization_ea: float = 15.0
    neutralization_log_a: float = 5.0
    gas_constant_r: float = 0.008314


class DecisionConfig(BaseModel):
    """Thresholds for Trust-Weighted Arbitration and risk modulation."""
    twa_floor_confidence: float = 0.4
    twa_skepticism_threshold: float = 0.7
    blindbox_penalty_factor: float = 0.5
    physics_skepticism_trigger: float = 0.6
    physics_skepticism_boost: float = 0.2
    blind_keywords: List[str] = Field(default_factory=lambda: ["blind", "blocked", "compromised", "degraded", "failure"])


class RedundancyConfig(BaseModel):
    """Factors for sensor redundancy and cross-validation."""
    smoke_factor: float = 0.7
    heat_factor: float = 0.5
    blockage_factor: float = 0.3


class NoiseConfig(BaseModel):
    """Parameters for noise injection and stochastic simulation."""
    spike_magnitude_gauss_std: float = 5.0
    default_ambient_val: float = 25.0
    pulse_interval_s: float = 0.5


class RoutingConfig(BaseModel):
    """Parameters for dynamic safety routing and Tier thresholds."""
    weight_high: float = 1.0
    weight_medium: float = 0.5
    weight_complexity: float = 0.3
    weight_low: float = 0.1
    complexity_reagent_count: int = 5
    fast_path_sif_floor: float = 0.1
    skepticism_threshold: float = 1.1
    sif_lite_threshold: float = 0.3
    mandatory_experts_chemical: List[str] = Field(default_factory=lambda: ["toxicologist", "fire_safety"])


class TunerConfig(BaseModel):
    """Parameters for real-time calibration and EMA tuning."""
    learning_rate: float = 0.1
    min_calibration_dt: float = 5.0
    default_u_adj: float = 0.95


class GlobalConfig(BaseModel):
    """Root configuration object."""
    lab_defaults: LabConfig = Field(default_factory=LabConfig)
    environment_physics: PhysicsConfig = Field(default_factory=PhysicsConfig)
    simulation_constants: SimulationConfig = Field(default_factory=SimulationConfig)
    surrogate_settings: SurrogateConfig = Field(default_factory=SurrogateConfig)
    agent_thresholds: AgentThresholds = Field(default_factory=AgentThresholds)
    reputation_settings: ReputationConfig = Field(default_factory=ReputationConfig)
    recalibration_settings: RecalibrationConfig = Field(default_factory=RecalibrationConfig)
    decision_settings: DecisionConfig = Field(default_factory=DecisionConfig)
    redundancy_settings: RedundancyConfig = Field(default_factory=RedundancyConfig)
    noise_settings: NoiseConfig = Field(default_factory=NoiseConfig)
    tuner_settings: TunerConfig = Field(default_factory=TunerConfig)
    boiling_point_settings: BoilingPointConfig = Field(default_factory=BoilingPointConfig)
    kinetics_settings: KineticsConfig = Field(default_factory=KineticsConfig)
    routing_parameters: RoutingConfig = Field(default_factory=RoutingConfig)
    reasoning_weights: Dict[str, float] = Field(default_factory=lambda: {
        "physical_risk": 0.4,
        "toxicological_risk": 0.3,
        "regulatory_risk": 0.3
    })
    benign_whitelist: List[str] = Field(default_factory=list)
    agent_issue_keywords: Dict[str, List[str]] = Field(default_factory=dict)

    @model_validator(mode='after')
    def check_physical_consistency(self) -> 'GlobalConfig':
        """Ensure different parts of the config don't contradict each other."""
        # Example 1: Max exotherm should be realistically higher than ambient
        if self.environment_physics.max_allowed_exotherm_c <= self.environment_physics.ambient_temp_c:
            raise ValueError(
                f"Max allowed exotherm ({self.environment_physics.max_allowed_exotherm_c}°C) "
                f"cannot be equal to or lower than ambient temperature ({self.environment_physics.ambient_temp_c}°C)."
            )
        
        # Example 2: Lab micro-limits should be smaller than macro-limits
        if self.environment_physics.micro_grams >= self.environment_physics.lab_grams_max:
             raise ValueError("Micro-scale gram limit must be smaller than macro-scale limit.")

        # Phase 5: Externalize Domain Knowledge Fallback
        if not self.benign_whitelist:
            import json
            from pathlib import Path
            data_file = Path(__file__).parent.parent / "data" / "benign_whitelist.json"
            if data_file.exists():
                try:
                    self.benign_whitelist = json.loads(data_file.read_text())
                except Exception as e:
                    import logging
                    logging.getLogger(__name__).warning(f"Failed to load default benign whitelist: {e}")

        return self
