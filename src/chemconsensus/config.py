"""Configuration management for ChemConsensus — supports multiple LLM providers."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from dotenv import load_dotenv


class LLMProvider(str, Enum):
    """Supported LLM provider backends."""
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    OPENAI_COMPATIBLE = "openai-compatible"
    DEEPSEEK = "deepseek"
    ZHIPU = "zhipu"
    OLLAMA = "ollama"
    HUGGINGFACE = "huggingface"
    GOOGLE = "google"

    @classmethod
    def from_string(cls, value: str) -> LLMProvider:
        """Parse a provider string, case-insensitive."""
        clean = value.strip().lower()
        for member in cls:
            if member.value == clean:
                return member
        raise ValueError(
            f"Unknown LLM provider: {value!r}. "
            f"Supported: {', '.join(m.value for m in cls)}"
        )


# Default base URLs for each provider
PROVIDER_BASE_URLS: dict[LLMProvider, str] = {
    LLMProvider.OPENAI: "https://api.openai.com/v1",
    LLMProvider.ANTHROPIC: "",  # Anthropic SDK handles this
    LLMProvider.DEEPSEEK: "https://api.deepseek.com/v1",
    LLMProvider.ZHIPU: "https://open.bigmodel.cn/api/paas/v4",
    LLMProvider.OLLAMA: "http://localhost:11434/v1",
    LLMProvider.HUGGINGFACE: "https://api-inference.huggingface.co/models",
}

# Default models for providers that have their own model naming
PROVIDER_DEFAULT_MODELS: dict[LLMProvider, dict[str, str]] = {
    LLMProvider.DEEPSEEK: {
        "planner": "deepseek-chat",
        "safety": "deepseek-chat",
        "arbiter": "deepseek-chat",
    },
    LLMProvider.ZHIPU: {
        "planner": "glm-4-plus",
        "safety": "glm-4-plus",
        "arbiter": "glm-4-plus",
    },
    LLMProvider.OLLAMA: {
        "planner": "llama3.1:8b",
        "safety": "llama3.1:8b",
        "arbiter": "llama3.1:8b",
        "vision": "llava:latest",
    },
}


@dataclass
class AgentConfig:
    """Configuration for a specific expert agent's LLM connection.
    
    This allows for heterogeneous model providers within the same committee.
    If a field is None, the system falls back to global Config defaults.
    """
    provider: LLMProvider | None = None
    model: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    temperature: float | None = None

@dataclass
class Config:
    """Application configuration loaded from environment variables.

    Supports multiple LLM providers:
        - openai: Direct OpenAI API
        - anthropic: Direct Anthropic API
        - openai-compatible: Any OpenAI-compatible endpoint (aihubmix, OpenRouter, vLLM)
        - deepseek: DeepSeek API
        - zhipu: Zhipu AI (智谱) API
        - ollama: Local Ollama server
        - huggingface: HuggingFace Inference API
    """

    # Provider selection
    provider: LLMProvider = LLMProvider.OPENAI

    # API key (for cloud providers)
    api_key: str = ""

    # Base URL (auto-set per provider, overridable)
    base_url: str = ""

    # Model selection (global defaults)
    planner_model: str = "gpt-4o"
    arbiter_model: str = "claude-sonnet-4-20250514"
    safety_model: str = "gpt-4o"  # default for all committee agents
    vision_model: str = "gpt-4o"  # default for multi-modal vision guard
    vision_provider: LLMProvider | None = None # Explicit provider for Vision (e.g., Google for Gemini Video)

    # Per-agent model overrides (legacy & heterogeneous committee)
    toxicologist_model: str = ""
    instrument_model: str = ""
    logistics_model: str = ""
    
    # Phase 7: Granular agent overrides (provider, url, key, model)
    # Keys should be slugified agent names (e.g., "toxicologist", "chemical_engineer")
    agent_overrides: dict[str, AgentConfig] = field(
        default_factory=dict,
        metadata={"description": "Per-agent LLM overrides mapped by agent_key (e.g., 'toxicologist')."}
    )

    # Per-agent temperature (committee diversity)
    planner_temperature: float = 0.3
    toxicologist_temperature: float = 0.2   # Conservative
    instrument_temperature: float = 0.3     # Neutral
    logistics_temperature: float = 0.4      # Exploratory
    arbiter_temperature: float = 0.2        # Decisive

    # Consensus protocol
    max_consensus_rounds: int = 3
    monte_carlo_iterations: int = 10 # Default for safety simulation
    
    # Phase 5: Steel-Core Sensor Sanity & Safety Thresholds
    # Detects impossible physical values or rate-of-change glitches.
    sensor_max_temp: float = 500.0  # Max realistic reactor T (Celsius)
    sensor_min_temp: float = -50.0  # Min reactor T (Celsius)
    sensor_max_jump: float = 50.0   # Max allowed T change per reading (C/min)

    # Phase 6: MoE-inspired Dynamic Orchestration
    skipping_threshold: float = 0.3 # SIF below which Tier 1/2 experts are skipped
    tiered_routing_enabled: bool = True

    # Phase 15: Generality & Physics Constants
    u_val_baseline: float = 5.0        # Global heat transfer coefficient (W/K)
    ambient_temp: float = 25.0         # Default lab ambient temperature (Celsius)
    simulation_dt: float = 300.0       # Simulation time step (seconds)
    default_cooling_w: float = 0.5     # Default active cooling power (Watts)
    calibration_learning_rate: float = 0.05
    anomaly_threshold_w: float = 5.0   # Heat flux discrepancy to trigger side-reaction alert (Watts)
    viscosity_ref_pa_s: float = 0.001 # Reference viscosity (water) for U-scaling
    viscosity_polymer_limit_pa_s: float = 0.5 # Default predicted viscosity for polymerizing steps
    rheo_risk_threshold_pa_s: float = 0.1 # Threshold to flag rheological danger to agents
    mc_variance_threshold: float = 10.0 # Spread in °C to trigger escalation
    
    # Phase 36: Stochastic & Hardware Limits
    vessel_pressure_limit_bar: float = 10.0
    max_allowed_exotherm_c: float = 50.0
    auto_acceleration_threshold_pa_s: float = 0.1 # Viscosity at which Trommsdorff starts
    monte_carlo_iter_predict: int = 5 # Number of samples for stochastic prediction

    # Phase 10.5: Spatial Hazard Parameters
    # Decoupling physics from code logic
    fire_threshold_c: float = 200.0
    smoke_threshold_c: float = 100.0
    zone_propagation_chance: float = 0.5   # Probability of cascade per update
    zone_recovery_temp_drop: float = 5.0   # Degrees below threshold for recovery
    
    # Propagation Matrix: [Source Zone -> Target Zone]
    # Represented as a list of tuples to keep it flat in the env vars if needed
    # Default: Hood fires impact the nearby Bench.
    zone_interaction_matrix: list[tuple[str, str]] = field(
        default_factory=lambda: [("fume_hood", "bench"), ("bench", "fume_hood")]
    )

    # PubChem API
    pubchem_base_url: str = "https://pubchem.ncbi.nlm.nih.gov/rest/pug"

    # Legacy compatibility
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    google_api_key: str = ""

    # Laboratory Environment (Default for testing)
    lab_humidity: float = 45.0
    lab_temperature: float = 22.0
    fume_hood_operational: bool = True
    glovebox_operational: bool = True
    lab_budget: float = 1000.0

    # WeChat Notification
    wechat_webhook_url: str = ""
    wecom_corpid: str = ""
    wecom_corpsecret: str = ""
    wecom_agentid: str = ""
    pushplus_token: str = ""

    def __post_init__(self):
        if self.agent_overrides is None:
            self.agent_overrides = {}

    @classmethod
    def from_env(cls, env_file: str | Path | None = None) -> Config:
        """Load configuration from environment variables and .env file."""
        if env_file:
            load_dotenv(env_file)
        else:
            load_dotenv()

        provider_str = os.getenv("LLM_PROVIDER", "openai")
        provider = LLMProvider.from_string(provider_str)

        api_key = os.getenv("LLM_API_KEY", "")
        base_url = os.getenv("LLM_BASE_URL", "")

        # If base_url not set, use provider default
        if not base_url and provider in PROVIDER_BASE_URLS:
            base_url = PROVIDER_BASE_URLS[provider]

        # Model defaults per provider
        defaults = PROVIDER_DEFAULT_MODELS.get(provider, {})
        planner_model = os.getenv("PLANNER_MODEL", defaults.get("planner", "gpt-4o"))
        safety_model = os.getenv("SAFETY_MODEL", defaults.get("safety", "gpt-4o"))
        arbiter_model = os.getenv("ARBITER_MODEL", defaults.get("arbiter", "claude-sonnet-4-20250514"))
        vision_model = os.getenv("VISION_MODEL", defaults.get("vision", arbiter_model)) # fallback to arbiter if none provided

        # Legacy: fall back to individual provider keys
        openai_key = os.getenv("OPENAI_API_KEY", "")
        anthropic_key = os.getenv("ANTHROPIC_API_KEY", "")
        google_key = os.getenv("GOOGLE_API_KEY", "")
        
        vision_provider_str = os.getenv("VISION_PROVIDER", "")
        vision_provider = LLMProvider.from_string(vision_provider_str) if vision_provider_str else None

        if not api_key:
            if provider == LLMProvider.OPENAI and openai_key:
                api_key = openai_key
            elif provider == LLMProvider.ANTHROPIC and anthropic_key:
                api_key = anthropic_key
            elif provider == LLMProvider.GOOGLE and google_key:
                api_key = google_key

        # Phase 7: Load Agent Overrides (Truly Generic)
        agent_overrides: dict[str, AgentConfig] = {}
        # Parse all environment variables that match {NAME}_{PROVIDER/MODEL/etc.}
        # This allows users to add brand new agents (e.g., REGULATORY_ADVISOR_...) 
        # without modifying Config.py code.
        valid_props = {"PROVIDER", "MODEL", "BASE_URL", "API_KEY", "TEMPERATURE"}
        
        # We also keep the list for explicit typing if needed, but the loop is dynamic
        for key, value in os.environ.items():
            for prop in valid_props:
                if key.endswith(f"_{prop}"):
                    # Agent name is the part before the last underscore
                    name_part = key[:-(len(prop)+1)].lower()
                    
                    # Skip common global ones like LLM_ or SAFETY_
                    if name_part in ["llm", "safety", "planner", "arbiter", "vision", "router"]:
                        continue # These are handled separately or as defaults
                    
                    if name_part not in agent_overrides:
                        agent_overrides[name_part] = AgentConfig()
                    
                    # Set the property
                    cv = agent_overrides[name_part]
                    if prop == "PROVIDER": cv.provider = LLMProvider.from_string(value)
                    elif prop == "MODEL": cv.model = value
                    elif prop == "BASE_URL": cv.base_url = value
                    elif prop == "API_KEY": cv.api_key = value
                    elif prop == "TEMPERATURE": cv.temperature = float(value)

        return cls(
            provider=provider,
            api_key=api_key,
            base_url=base_url,
            planner_model=planner_model,
            arbiter_model=arbiter_model,
            safety_model=safety_model,
            vision_model=vision_model,
            vision_provider=vision_provider,
            toxicologist_model=os.getenv("TOXICOLOGIST_MODEL", ""),
            instrument_model=os.getenv("INSTRUMENT_MODEL", ""),
            logistics_model=os.getenv("LOGISTICS_MODEL", ""),
            agent_overrides=agent_overrides,
            max_consensus_rounds=int(os.getenv("MAX_CONSENSUS_ROUNDS", "3")),
            monte_carlo_iterations=int(os.getenv("MONTE_CARLO_ITERATIONS", "10")),
            sensor_max_temp=float(os.getenv("SENSOR_MAX_TEMP", "500.0")),
            sensor_min_temp=float(os.getenv("SENSOR_MIN_TEMP", "-50.0")),
            sensor_max_jump=float(os.getenv("SENSOR_MAX_JUMP", "50.0")),
            skipping_threshold=float(os.getenv("SKIPPING_THRESHOLD", "0.3")),
            tiered_routing_enabled=os.getenv("TIERED_ROUTING_ENABLED", "true").lower() == "true",
            openai_api_key=api_key if provider == LLMProvider.OPENAI else openai_key,
            anthropic_api_key=api_key if provider == LLMProvider.ANTHROPIC else anthropic_key,
            google_api_key=api_key if provider == LLMProvider.GOOGLE else google_key,
            lab_humidity=float(os.getenv("LAB_HUMIDITY", "45.0")),
            lab_temperature=float(os.getenv("LAB_TEMPERATURE", "22.0")),
            fume_hood_operational=os.getenv("FUME_HOOD_OPERATIONAL", "true").lower() == "true",
            glovebox_operational=os.getenv("GLOVEBOX_OPERATIONAL", "true").lower() == "true",
            lab_budget=float(os.getenv("LAB_BUDGET", "1000.0")),
            wechat_webhook_url=os.getenv("WECHAT_WEBHOOK_URL", ""),
            wecom_corpid=os.getenv("WECOM_CORPID", ""),
            wecom_corpsecret=os.getenv("WECOM_CORPSECRET", ""),
            wecom_agentid=os.getenv("WECOM_AGENTID", ""),
            pushplus_token=os.getenv("PUSHPLUS_TOKEN", ""),
            u_val_baseline=float(os.getenv("U_VAL_BASELINE", "5.0")),
            ambient_temp=float(os.getenv("AMBIENT_TEMP", "25.0")),
            simulation_dt=float(os.getenv("SIMULATION_DT", "300.0")),
            default_cooling_w=float(os.getenv("DEFAULT_COOLING_W", "0.5")),
            calibration_learning_rate=float(os.getenv("CALIBRATION_LEARNING_RATE", "0.05")),
            anomaly_threshold_w=float(os.getenv("ANOMALY_THRESHOLD_W", "5.0")),
            viscosity_ref_pa_s=float(os.getenv("VISCOSITY_REF_PA_S", "0.001")),
            viscosity_polymer_limit_pa_s=float(os.getenv("VISCOSITY_POLYMER_LIMIT", "0.5")),
            rheo_risk_threshold_pa_s=float(os.getenv("RHEO_RISK_THRESHOLD", "0.1")),
            mc_variance_threshold=float(os.getenv("MC_VARIANCE_THRESHOLD", "10.0")),
            vessel_pressure_limit_bar=float(os.getenv("VESSEL_PRESSURE_LIMIT", "10.0")),
            max_allowed_exotherm_c=float(os.getenv("MAX_EXOTHERM_LIMIT", "50.0")),
            auto_acceleration_threshold_pa_s=float(os.getenv("AUTO_ACCEL_THRESHOLD", "0.1")),
            monte_carlo_iter_predict=int(os.getenv("MC_ITER_PREDICT", "5")),
        )

    @property
    def has_api_key(self) -> bool:
        """Whether an API key is configured (not needed for Ollama)."""
        if self.provider == LLMProvider.OLLAMA:
            return True  # Ollama doesn't need an API key
        return bool(self.api_key and not self.api_key.startswith("sk-your-"))

    # Legacy compatibility properties
    @property
    def has_openai(self) -> bool:
        if self.provider in (LLMProvider.OPENAI, LLMProvider.OPENAI_COMPATIBLE,
                             LLMProvider.DEEPSEEK, LLMProvider.ZHIPU, LLMProvider.OLLAMA):
            return self.has_api_key
        return bool(self.openai_api_key and self.openai_api_key != "sk-your-openai-key-here")

    @property
    def has_anthropic(self) -> bool:
        if self.provider == LLMProvider.ANTHROPIC:
            return self.has_api_key
        return bool(self.anthropic_api_key and self.anthropic_api_key != "sk-ant-your-anthropic-key-here")

    def describe(self) -> str:
        """Return a human-readable description of the configuration."""
        key_preview = f"{self.api_key[:8]}...{self.api_key[-4:]}" if len(self.api_key) > 12 else "***"
        return (
            f"Provider: {self.provider.value}\n"
            f"Base URL: {self.base_url or '(default)'}\n"
            f"API Key: {key_preview}\n"
            f"Models: planner={self.planner_model}, "
            f"safety={self.safety_model}, arbiter={self.arbiter_model}, vision={self.vision_model}"
        )
