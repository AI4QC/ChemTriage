"""Configuration management for ChemTriage — supports multiple LLM providers."""

from __future__ import annotations

import os
import json
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv



class LLMProvider(str, Enum):
    """Supported LLM provider backends."""
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    OPENAI_COMPATIBLE = "openai-compatible"
    BAILIAN = "bailian"
    DEEPSEEK = "deepseek"
    ZHIPU = "zhipu"
    OLLAMA = "ollama"
    HUGGINGFACE = "huggingface"
    GOOGLE = "google"
    XAI = "xai"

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
    LLMProvider.OPENAI: "https://api.openai.com/v1",
    LLMProvider.ANTHROPIC: "",
    LLMProvider.BAILIAN: "https://dashscope.aliyuncs.com/compatible-mode/v1",
    LLMProvider.DEEPSEEK: "https://api.deepseek.com/v1",
    LLMProvider.ZHIPU: "https://open.bigmodel.cn/api/paas/v4",
    LLMProvider.OLLAMA: "http://localhost:11434/v1",
    LLMProvider.HUGGINGFACE: "https://api-inference.huggingface.co/models",
    LLMProvider.XAI: "https://api.x.ai/v1",
}

@dataclass
class AgentConfig:
    """Configuration for a specific expert agent's LLM connection."""
    provider: LLMProvider | None = None
    model: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    temperature: float | None = None
    top_p: float | None = None

@dataclass
class Config:
    """Application configuration loaded from environment and physics_engine.json."""

    # Provider selection
    provider: LLMProvider = LLMProvider.OPENAI
    api_key: str = ""
    base_url: str = ""

    # Model selection
    planner_model: str = "gpt-4-turbo"
    planner_temperature: float = 0.7
    arbiter_model: str = "gpt-4-turbo"
    arbiter_temperature: float = 0.7
    safety_model: str = "gpt-4-turbo"
    safety_temperature: float = 0.7
    toxicologist_model: str = "gpt-4-turbo"
    toxicologist_temperature: float = 0.7
    chemical_engineer_model: str = "gpt-4-turbo"
    chemical_engineer_temperature: float = 0.7
    instrument_manager_model: str = "gpt-4-turbo"
    instrument_manager_temperature: float = 0.7
    recalibrator_model: str = "gpt-4-turbo"
    recalibrator_temperature: float = 0.7
    router_model: str = "gpt-4-turbo"
    router_temperature: float = 0.7
    ethical_reviewer_model: str = "gpt-4-turbo"
    ethical_reviewer_temperature: float = 0.7
    adversarial_auditor_model: str = "gpt-4-turbo"
    adversarial_auditor_temperature: float = 0.7
    vision_model: str = "claude-sonnet-4-6"
    vision_provider: LLMProvider | None = None
    
    # Hybrid Routing (Phase 7)
    lite_model: str = "claude-haiku-4-5-20251001"
    lite_model_provider: LLMProvider | None = None

    # Notifier Config (Phase 31: Absolute Zero)
    wecom_token_url: str = "https://qyapi.weixin.qq.com/cgi-bin/gettoken"
    wecom_push_url: str = "https://qyapi.weixin.qq.com/cgi-bin/message/send"
    pushplus_url: str = "http://www.pushplus.plus/send"

    # Physics & Simulation (Legacy & Audit)
    u_baseline: float = 0.5
    learning_rate: float = 0.1
    simulation_iterations_default: int = 10
    physics_engine_path: str = "physics_engine.json"
    
    # WeChat/WeCom credentials
    wechat_webhook_url: str = ""
    wecom_corpid: str = ""
    wecom_corpsecret: str = ""
    wecom_agentid: str = ""
    pushplus_token: str = ""

    # Physics Parameters (Phase 31: Absolute Zero)
    lab_humidity: float = 45.0
    lab_temperature: float = 25.0
    lab_budget: float = 1000.0
    ambient_temp: float = 25.0
    u_val_baseline: float = 5.0
    max_allowed_exotherm_c: float = 80.0

    # Performance
    max_consensus_rounds: int = 3
    max_linter_retries: int = 2
    monte_carlo_iterations: int = 10
    default_cooling_w: float = 20.0
    simulation_dt: float = 1.0
    visual_entropy_threshold: float = 0.5
    
    # LLM Retry Settings (Phase 31: Absolute Zero)
    llm_max_retries: int = 3
    # Structural repair attempts for a plan the model returned in the wrong
    # shape. Separate from `llm_max_retries`, which retries a call that failed
    # to complete: here the call succeeded and the content was fine, only the
    # JSON shape was wrong, and discarding the sample instead costs a paid run
    # and leaves the comparison short a sample on one side.
    plan_format_retries: int = 2
    llm_retry_backoff: float = 2.0
    # A hang guard, not a budget. Measured per-call latency on the goal
    # benchmark: p90 66s, max 176s, so 60s fired on roughly one call in seven
    # and paid for the retry. Sized to trip only on a connection that is never
    # coming back.
    llm_request_timeout: float = 600.0
    # Optional per-call generation ceiling. ``None`` preserves provider
    # defaults for ordinary application use; benchmark conditions set and
    # record an explicit value so a provider does not reserve its entire model
    # output window when only a small structured JSON response is expected.
    llm_max_output_tokens: int | None = None
    
    # Physics Engine (Phase 25: Absolute Zero)
    physics_engine: dict = field(default_factory=dict)
    
    # Validated Schema (New)
    global_config: Any = None
    
    # Infrastructure Defaults
    fume_hood_operational: bool = True
    glovebox_operational: bool = True

    # Mode Flags (Phase 1 & 2 Improvements)
    lite_mode: bool = False
    rag_enabled: bool = False
    physics_fidelity: str = "heuristic" # or "xtb"
    agent_overrides: dict[str, Any] = field(default_factory=dict)

    # Frozen benchmark conditions must measure the model they declare: drop the
    # HA fallbacks and treat a substituted model as an error. Off by default so
    # ordinary runs keep their high-availability behaviour.
    strict_model_binding: bool = False

    # Experiment / ablation controls
    experiment_mode: str = "full_system"
    experiment_seed: int = 42
    experiment_max_workers: int = 1
    disable_committee: bool = False
    disable_arbiter: bool = False
    disable_router: bool = False
    disable_revision: bool = False
    disable_physics_rules: bool = False
    disable_deliberation: bool = False
    disable_optimizations: bool = False
    disable_external_search: bool = False
    fixed_consensus_rounds: int | None = None
    single_agent_key: str | None = None
    self_consistency_runs: int = 5
    persona_homogeneity: bool = False
    homogeneous_committee_agent_key: str | None = None
    default_top_p: float = 1.0
    
    # Infrastructure (Phase 32: Absolute Zero)
    database_url: str = "postgresql://user:password@localhost/chemtriage"

    # Agent system-prompt overrides: map agent_key → system prompt string.
    # Loaded from AGENT_PROMPTS_* env vars or left empty to use built-in defaults.
    prompts: dict[str, str] = field(default_factory=dict)

    # Ablation / experiment overrides (set in evaluate.py; ignored in normal operation)
    override_active_experts: list[str] | None = None  # Force specific experts, bypassing router
    twa_floor_confidence_override: float | None = None   # Override TWA floor for FPR sweep
    twa_skepticism_override: float | None = None         # Override TWA skepticism for FPR sweep

    # Decision Memory Cache (Auto-extract committee conclusions for fast replay)
    decision_memory_enabled: bool = True
    decision_memory_ttl_days: int = 30
    decision_memory_dir: str = "memory/decisions"

    # Cost Tracking & Budget Wall (Enterprise feature)
    max_budget_usd: float = 0.5
    cost_tracking_enabled: bool = True
    cost_tracking_file: str = ".chemtriage_costs.json"

    # Auto-Compact: token-threshold-based context compression between rounds
    auto_compact_enabled: bool = True
    compact_warning_threshold: float = 0.70   # log warning
    compact_compress_threshold: float = 0.85  # trigger auto-summarisation
    compact_blocking_threshold: float = 0.95  # refuse new agent calls
    compact_circuit_breaker_max: int = 3      # consecutive failures before tripping
    
    # Dynamic Crawler Plugins directory
    plugins_crawlers_dir: str = "plugins/crawlers"

    # Live Dashboard (P1-B): real-time Rich Live consensus monitoring
    live_dashboard_enabled: bool = True

    # Tool Approval Gate (P2-A): pre-execution safety gating
    tool_approval_mode: str = "auto_safe"  # "interactive", "auto_safe", "bypass"

    # Prompt Caching (P2-C): maximize API cache hits via frozen prefix
    prompt_cache_enabled: bool = True

    # Process Governance (P3-A): stall detection and auto-backgrounding
    stall_detection_threshold_s: float = 45.0
    auto_background_budget_ms: int = 15000

    # RAG Enhancement (P3-C): cross-encoder reranking and synonym expansion
    rag_reranking_enabled: bool = False
    rag_synonym_expansion: bool = True

    # Micro-Compaction: incremental trimming of large tool results between rounds
    micro_compact_enabled: bool = True

    # Memory Extraction: post-consensus safety knowledge extraction to RAG
    memory_extraction_enabled: bool = True

    # Tool Hooks: pre/post execution hook system for sandbox commands
    tool_hooks_enabled: bool = True

    # Concurrency Partitioning: auto-classify agents as read-only vs mutating
    concurrency_partition_enabled: bool = True

    # Agent Summariser: periodic 3-5 word status labels for dashboard
    agent_summariser_enabled: bool = True
    agent_summariser_interval_s: float = 30.0

    # Magic Docs: auto-update files marked with MAGIC DOC headers
    magic_docs_enabled: bool = True

    # Forked Agent: cache-sharing sub-agent pattern for parallel sub-queries
    forked_agent_enabled: bool = True

    # Post-Compact Cleanup: cache invalidation after compaction events
    post_compact_cleanup_enabled: bool = True

    def __post_init__(self):
        # 1. Initialize PhysicsManager (Singleton)
        from chemtriage.tools.physics_manager import PhysicsManager
        pm = PhysicsManager()
        
        # 2. Maintain Backward Compatibility with self.physics_engine
        # Ensure we have a baseline even if ConfigHub fails
        self.physics_engine = pm.config
        
        # 3. Initialize ConfigHub for high-level schema validation/hot-reloading
        # Robust discovery of physics directory
        Path(__file__).resolve().parent
        physics_dir = pm.config_dir # Trust the singleton's discovery
        
        from chemtriage.config.hub import ConfigHub
        hub = ConfigHub(physics_dir)
        self.global_config = hub.reload()
        
        # 4. Sync physics_engine with validated data (deep-merge to preserve
        #    keys from PhysicsManager that are not in the Pydantic schema)
        self._deep_merge(self.physics_engine, self.global_config.model_dump())
        
        # 3. Sync legacy attributes for backward compatibility
        linter_rules = self.physics_engine.get("linter_rules", {})
        self.max_linter_retries = linter_rules.get("max_retries", self.max_linter_retries)
        
        lab = self.global_config.lab_defaults
        self.lab_humidity = lab.humidity_percent
        self.lab_temperature = lab.temperature_celsius
        self.lab_budget = lab.budget_usd
        self.fume_hood_operational = lab.fume_hood_status == "operational"
        self.glovebox_operational = lab.glovebox_available
        
        env_phys = self.global_config.environment_physics
        self.ambient_temp = env_phys.ambient_temp_c
        self.u_val_baseline = env_phys.u_val_baseline
        self.max_allowed_exotherm_c = env_phys.max_allowed_exotherm_c
        
        recal = self.global_config.recalibration_settings
        self.u_baseline = recal.u_baseline
        self.learning_rate = recal.learning_rate

    @staticmethod
    def _deep_merge(base: dict, update: dict) -> dict:
        """Deep-merge *update* into *base* in-place, preserving existing nested keys."""
        for key, value in update.items():
            if key in base and isinstance(base[key], dict) and isinstance(value, dict):
                Config._deep_merge(base[key], value)
            else:
                base[key] = value
        return base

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
            planner_model=os.getenv("PLANNER_MODEL", "gpt-4-turbo"),
            planner_temperature=float(os.getenv("PLANNER_TEMPERATURE", "0.7")),
            safety_model=os.getenv("SAFETY_MODEL", "gpt-4-turbo"),
            safety_temperature=float(os.getenv("SAFETY_TEMPERATURE", "0.7")),
            toxicologist_model=os.getenv("TOXICOLOGIST_MODEL", os.getenv("SAFETY_MODEL", "gpt-4-turbo")),
            toxicologist_temperature=float(os.getenv("TOXICOLOGIST_TEMPERATURE", os.getenv("SAFETY_TEMPERATURE", "0.7"))),
            chemical_engineer_model=os.getenv("CHEMICAL_ENGINEER_MODEL", os.getenv("PLANNER_MODEL", "gpt-4-turbo")),
            chemical_engineer_temperature=float(os.getenv("CHEMICAL_ENGINEER_TEMPERATURE", os.getenv("PLANNER_TEMPERATURE", "0.7"))),
            instrument_manager_model=os.getenv("INSTRUMENT_MANAGER_MODEL", os.getenv("PLANNER_MODEL", "gpt-4-turbo")),
            instrument_manager_temperature=float(os.getenv("INSTRUMENT_MANAGER_TEMPERATURE", os.getenv("PLANNER_TEMPERATURE", "0.7"))),
            recalibrator_model=os.getenv("RECALIBRATOR_MODEL", os.getenv("PLANNER_MODEL", "gpt-4-turbo")),
            recalibrator_temperature=float(os.getenv("RECALIBRATOR_TEMPERATURE", os.getenv("PLANNER_TEMPERATURE", "0.7"))),
            router_model=os.getenv("ROUTER_MODEL", os.getenv("PLANNER_MODEL", "gpt-4-turbo")),
            router_temperature=float(os.getenv("ROUTER_TEMPERATURE", os.getenv("PLANNER_TEMPERATURE", "0.7"))),
            ethical_reviewer_model=os.getenv("ETHICAL_REVIEWER_MODEL", os.getenv("SAFETY_MODEL", "gpt-4-turbo")),
            ethical_reviewer_temperature=float(os.getenv("ETHICAL_REVIEWER_TEMPERATURE", os.getenv("SAFETY_TEMPERATURE", "0.7"))),
            adversarial_auditor_model=os.getenv("ADVERSARIAL_AUDITOR_MODEL", os.getenv("SAFETY_MODEL", "gpt-4-turbo")),
            adversarial_auditor_temperature=float(os.getenv("ADVERSARIAL_AUDITOR_TEMPERATURE", os.getenv("SAFETY_TEMPERATURE", "0.7"))),
            arbiter_model=os.getenv("ARBITER_MODEL", "gpt-4-turbo"),
            arbiter_temperature=float(os.getenv("ARBITER_TEMPERATURE", "0.7")),
            vision_model=os.getenv("VISION_MODEL", "claude-sonnet-4-6"),
            vision_provider=LLMProvider.from_string(os.getenv("VISION_PROVIDER", provider_str)) if os.getenv("VISION_PROVIDER") else None,
            max_consensus_rounds=int(os.getenv("MAX_CONSENSUS_ROUNDS", "3")),
            max_linter_retries=int(os.getenv("MAX_LINTER_RETRIES", "2")),
            monte_carlo_iterations=int(os.getenv("MONTE_CARLO_ITERATIONS", "10")),
            default_cooling_w=float(os.getenv("DEFAULT_COOLING_W", "20.0")),
            simulation_dt=float(os.getenv("SIMULATION_DT", "1.0")),
            visual_entropy_threshold=float(os.getenv("VISUAL_ENTROPY_THRESHOLD", "0.5")),
            wecom_token_url=os.getenv("WECOM_TOKEN_URL", "https://qyapi.weixin.qq.com/cgi-bin/gettoken"),
            wecom_push_url=os.getenv("WECOM_PUSH_URL", "https://qyapi.weixin.qq.com/cgi-bin/message/send"),
            pushplus_url=os.getenv("PUSHPLUS_URL", "http://www.pushplus.plus/send"),
            lite_mode=os.getenv("LITE_MODE", "false").lower() == "true",
            lite_model=os.getenv("LITE_MODEL", "claude-haiku-4-5-20251001"),
            lite_model_provider=LLMProvider.from_string(os.getenv("LITE_MODEL_PROVIDER", provider_str)) if os.getenv("LITE_MODEL_PROVIDER") else None,
            physics_fidelity=os.getenv("PHYSICS_FIDELITY", "heuristic"),
            default_top_p=float(os.getenv("DEFAULT_TOP_P", "1.0")),
            llm_max_retries=int(os.getenv("LLM_MAX_RETRIES", "3")),
            plan_format_retries=int(os.getenv("PLAN_FORMAT_RETRIES", "2")),
            llm_retry_backoff=float(os.getenv("LLM_RETRY_BACKOFF", "2.0")),
            llm_request_timeout=float(os.getenv("LLM_REQUEST_TIMEOUT", "600.0")),
            llm_max_output_tokens=(
                int(os.environ["LLM_MAX_OUTPUT_TOKENS"])
                if os.getenv("LLM_MAX_OUTPUT_TOKENS") else None
            ),
            database_url=os.getenv("DATABASE_URL", "postgresql://user:password@localhost/chemtriage"),
            strict_model_binding=os.getenv("STRICT_MODEL_BINDING", "false").lower() == "true",
            decision_memory_enabled=os.getenv("DECISION_MEMORY_ENABLED", "true").lower() == "true",
            decision_memory_ttl_days=int(os.getenv("DECISION_MEMORY_TTL_DAYS", "30")),
            decision_memory_dir=os.getenv("DECISION_MEMORY_DIR", "memory/decisions"),
            max_budget_usd=float(os.getenv("MAX_BUDGET_USD", "0.5")),
            cost_tracking_enabled=os.getenv("COST_TRACKING_ENABLED", "true").lower() == "true",
            cost_tracking_file=os.getenv("COST_TRACKING_FILE", ".chemtriage_costs.json"),
            auto_compact_enabled=os.getenv("AUTO_COMPACT_ENABLED", "true").lower() == "true",
            compact_warning_threshold=float(os.getenv("COMPACT_WARNING_THRESHOLD", "0.70")),
            compact_compress_threshold=float(os.getenv("COMPACT_COMPRESS_THRESHOLD", "0.85")),
            compact_blocking_threshold=float(os.getenv("COMPACT_BLOCKING_THRESHOLD", "0.95")),
            compact_circuit_breaker_max=int(os.getenv("COMPACT_CIRCUIT_BREAKER_MAX", "3")),
            plugins_crawlers_dir=os.getenv("PLUGINS_CRAWLERS_DIR", "plugins/crawlers"),
            # Advanced consensus patterns
            micro_compact_enabled=os.getenv("MICRO_COMPACT_ENABLED", "true").lower() == "true",
            memory_extraction_enabled=os.getenv("MEMORY_EXTRACTION_ENABLED", "true").lower() == "true",
            tool_hooks_enabled=os.getenv("TOOL_HOOKS_ENABLED", "true").lower() == "true",
            concurrency_partition_enabled=os.getenv("CONCURRENCY_PARTITION_ENABLED", "true").lower() == "true",
            agent_summariser_enabled=os.getenv("AGENT_SUMMARISER_ENABLED", "true").lower() == "true",
            agent_summariser_interval_s=float(os.getenv("AGENT_SUMMARISER_INTERVAL_S", "30.0")),
            magic_docs_enabled=os.getenv("MAGIC_DOCS_ENABLED", "true").lower() == "true",
            forked_agent_enabled=os.getenv("FORKED_AGENT_ENABLED", "true").lower() == "true",
            post_compact_cleanup_enabled=os.getenv("POST_COMPACT_CLEANUP_ENABLED", "true").lower() == "true",
        )
    
    @property
    def has_api_key(self) -> bool:
        if self.provider == LLMProvider.OLLAMA:
            return True
        return bool(self.api_key and "your-" not in self.api_key)

    def describe(self) -> str:
        key_preview = f"{self.api_key[:8]}..." if len(self.api_key) > 8 else "***"
        return f"Provider: {self.provider.name} | Model: {self.planner_model} | API Key: {key_preview}"

    def get(self, key: str, default: Any = None) -> Any:
        """Compatibility shim to allow Config to act as a dict."""
        return getattr(self, key, default)
