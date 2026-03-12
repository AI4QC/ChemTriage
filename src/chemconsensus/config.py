"""Configuration management for ChemConsensus — supports multiple LLM providers."""

from __future__ import annotations

import os
import json
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from dotenv import load_dotenv
from chemconsensus import constants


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
        )


# Default base URLs for each provider
PROVIDER_BASE_URLS: dict[LLMProvider, str] = {
    LLMProvider.OPENAI: constants.DEFAULT_OPENAI_BASE_URL,
    LLMProvider.ANTHROPIC: "",
    LLMProvider.DEEPSEEK: constants.DEFAULT_DEEPSEEK_BASE_URL,
    LLMProvider.ZHIPU: constants.DEFAULT_ZHIPU_BASE_URL,
    LLMProvider.OLLAMA: constants.DEFAULT_OLLAMA_BASE_URL,
    LLMProvider.HUGGINGFACE: constants.DEFAULT_HUGGINGFACE_BASE_URL,
}

@dataclass
class AgentConfig:
    """Configuration for a specific expert agent's LLM connection."""
    provider: LLMProvider | None = None
    model: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    temperature: float | None = None

@dataclass
class Config:
    """Application configuration loaded from environment and physics_engine.json."""

    # Provider selection
    provider: LLMProvider = LLMProvider.OPENAI
    api_key: str = ""
    base_url: str = ""

    # Model selection
    planner_model: str = constants.DEFAULT_PLANNER_MODEL
    planner_temperature: float = constants.DEFAULT_LLM_TEMP
    arbiter_model: str = constants.DEFAULT_ARBITER_MODEL
    arbiter_temperature: float = constants.DEFAULT_LLM_TEMP
    safety_model: str = constants.DEFAULT_SAFETY_MODEL
    safety_temperature: float = constants.DEFAULT_LLM_TEMP
    toxicologist_model: str = constants.DEFAULT_SAFETY_MODEL
    toxicologist_temperature: float = constants.DEFAULT_LLM_TEMP
    chemical_engineer_model: str = constants.DEFAULT_PLANNER_MODEL
    chemical_engineer_temperature: float = constants.DEFAULT_LLM_TEMP
    instrument_manager_model: str = constants.DEFAULT_PLANNER_MODEL
    instrument_manager_temperature: float = constants.DEFAULT_LLM_TEMP
    recalibrator_model: str = constants.DEFAULT_PLANNER_MODEL
    recalibrator_temperature: float = constants.DEFAULT_LLM_TEMP
    router_model: str = constants.DEFAULT_PLANNER_MODEL
    router_temperature: float = constants.DEFAULT_LLM_TEMP
    vision_model: str = constants.DEFAULT_VISION_MODEL
    vision_provider: LLMProvider | None = None

    # Notifier Config (Phase 31: Absolute Zero)
    wecom_token_url: str = constants.DEFAULT_WECOM_TOKEN_URL
    wecom_push_url: str = constants.DEFAULT_WECOM_PUSH_URL
    pushplus_url: str = constants.DEFAULT_PUSHPLUS_URL
    
    # WeChat/WeCom credentials
    wechat_webhook_url: str = ""
    wecom_corpid: str = ""
    wecom_corpsecret: str = ""
    wecom_agentid: str = ""
    pushplus_token: str = ""

    # Performance
    max_consensus_rounds: int = int(constants.DEFAULT_AVG_ROUNDS)
    monte_carlo_iterations: int = 10
    default_cooling_w: float = 20.0
    simulation_dt: float = 1.0
    visual_entropy_threshold: float = 0.5
    
    # Physics Engine (Phase 25: Absolute Zero)
    physics_engine: dict = field(default_factory=dict)
    
    # Infrastructure Defaults
    fume_hood_operational: bool = constants.LITERAL_TRUE
    glovebox_operational: bool = constants.LITERAL_TRUE

    # Mode Flags (Phase 1 & 2 Improvements)
    lite_mode: bool = constants.LITERAL_FALSE
    rag_enabled: bool = constants.LITERAL_FALSE
    physics_fidelity: str = "heuristic" # or "xtb"
    agent_overrides: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        # Load Physics Engine
        root = Path(__file__).resolve().parent.parent.parent
        cfg_path = root / "data" / "physics_engine.json"
        if cfg_path.exists():
            with open(cfg_path, "r") as f:
                self.physics_engine = json.load(f)
        
        # Sync with lab defaults
        lab = self.physics_engine.get("lab_defaults", {})
        self.lab_humidity = lab.get("humidity_percent", constants.DEFAULT_HUMIDITY_PERCENT)
        self.lab_temperature = lab.get("temperature_celsius", constants.DEFAULT_ROOM_TEMP_C)
        self.lab_budget = lab.get("budget_usd", constants.DEFAULT_BUDGET_USD)
        self.fume_hood_operational = lab.get("fume_hood_status", constants.DEFAULT_FUME_HOOD_STATUS) == constants.DEFAULT_FUME_HOOD_STATUS
        self.glovebox_operational = lab.get("glovebox_available", constants.LITERAL_TRUE)
        
        # Sync with environment physics
        env_phys = self.physics_engine.get("environment_physics", {})
        self.ambient_temp = env_phys.get("ambient_temp_c", constants.DEFAULT_ROOM_TEMP_C)
        self.u_val_baseline = env_phys.get("u_val_baseline", constants.DEFAULT_U_VALUE)
        self.max_allowed_exotherm_c = env_phys.get("max_allowed_exotherm_c", constants.DEFAULT_MAX_EXOTHERM_C)

    @classmethod
    def from_env(cls, env_file: str | Path | None = None) -> Config:
        """Load configuration from environment variables."""
        if env_file:
            load_dotenv(env_file)
        else:
            load_dotenv()

        provider_str = os.getenv("LLM_PROVIDER", "openai")
        provider = LLMProvider.from_string(provider_str)
        api_key = os.getenv("LLM_API_KEY", "")
        base_url = os.getenv("LLM_BASE_URL", PROVIDER_BASE_URLS.get(provider, ""))

        return cls(
            provider=provider,
            api_key=api_key,
            base_url=base_url,
            planner_model=os.getenv("PLANNER_MODEL", constants.DEFAULT_PLANNER_MODEL),
            planner_temperature=float(os.getenv("PLANNER_TEMPERATURE", str(constants.DEFAULT_LLM_TEMP))),
            safety_model=os.getenv("SAFETY_MODEL", constants.DEFAULT_SAFETY_MODEL),
            safety_temperature=float(os.getenv("SAFETY_TEMPERATURE", str(constants.DEFAULT_LLM_TEMP))),
            toxicologist_model=os.getenv("TOXICOLOGIST_MODEL", os.getenv("SAFETY_MODEL", constants.DEFAULT_SAFETY_MODEL)),
            toxicologist_temperature=float(os.getenv("TOXICOLOGIST_TEMPERATURE", os.getenv("SAFETY_TEMPERATURE", str(constants.DEFAULT_LLM_TEMP)))),
            chemical_engineer_model=os.getenv("CHEMICAL_ENGINEER_MODEL", os.getenv("PLANNER_MODEL", constants.DEFAULT_PLANNER_MODEL)),
            chemical_engineer_temperature=float(os.getenv("CHEMICAL_ENGINEER_TEMPERATURE", os.getenv("PLANNER_TEMPERATURE", str(constants.DEFAULT_LLM_TEMP)))),
            instrument_manager_model=os.getenv("INSTRUMENT_MANAGER_MODEL", os.getenv("PLANNER_MODEL", constants.DEFAULT_PLANNER_MODEL)),
            instrument_manager_temperature=float(os.getenv("INSTRUMENT_MANAGER_TEMPERATURE", os.getenv("PLANNER_TEMPERATURE", str(constants.DEFAULT_LLM_TEMP)))),
            recalibrator_model=os.getenv("RECALIBRATOR_MODEL", os.getenv("PLANNER_MODEL", constants.DEFAULT_PLANNER_MODEL)),
            recalibrator_temperature=float(os.getenv("RECALIBRATOR_TEMPERATURE", os.getenv("PLANNER_TEMPERATURE", str(constants.DEFAULT_LLM_TEMP)))),
            router_model=os.getenv("ROUTER_MODEL", os.getenv("PLANNER_MODEL", constants.DEFAULT_PLANNER_MODEL)),
            router_temperature=float(os.getenv("ROUTER_TEMPERATURE", os.getenv("PLANNER_TEMPERATURE", str(constants.DEFAULT_LLM_TEMP)))),
            arbiter_model=os.getenv("ARBITER_MODEL", constants.DEFAULT_ARBITER_MODEL),
            arbiter_temperature=float(os.getenv("ARBITER_TEMPERATURE", str(constants.DEFAULT_LLM_TEMP))),
            max_consensus_rounds=int(os.getenv("MAX_CONSENSUS_ROUNDS", "3")),
            monte_carlo_iterations=int(os.getenv("MONTE_CARLO_ITERATIONS", "10")),
            default_cooling_w=float(os.getenv("DEFAULT_COOLING_W", "20.0")),
            simulation_dt=float(os.getenv("SIMULATION_DT", "1.0")),
            visual_entropy_threshold=float(os.getenv("VISUAL_ENTROPY_THRESHOLD", "0.5")),
            wecom_token_url=os.getenv("WECOM_TOKEN_URL", constants.DEFAULT_WECOM_TOKEN_URL),
            wecom_push_url=os.getenv("WECOM_PUSH_URL", constants.DEFAULT_WECOM_PUSH_URL),
            pushplus_url=os.getenv("PUSHPLUS_URL", constants.DEFAULT_PUSHPLUS_URL),
            lite_mode=os.getenv("LITE_MODE", "false").lower() == "true",
            physics_fidelity=os.getenv("PHYSICS_FIDELITY", "heuristic")
        )

    @property
    def has_api_key(self) -> bool:
        if self.provider == LLMProvider.OLLAMA:
            return constants.LITERAL_TRUE
        return bool(self.api_key and "your-" not in self.api_key)

    def describe(self) -> str:
        key_preview = f"{self.api_key[:8]}..." if len(self.api_key) > 8 else "***"
        return f"Provider: {self.provider.name} | Model: {self.planner_model} | API Key: {key_preview}"
