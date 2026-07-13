"""Base Agent class for ChemConsensus — multi-provider LLM support."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from abc import ABC, abstractmethod
from typing import Any

from json_repair import repair_json
from rich.console import Console

from jinja2 import Template
from chemconsensus.callbacks import dispatch_status_callback
from chemconsensus.config import Config, LLMProvider, AgentConfig
from chemconsensus.models.schemas import SafetyTier, EnvironmentContext
from chemconsensus.agents.llm_client import LLMClient
from chemconsensus.agents.prompt_cache import DYNAMIC_BOUNDARY

# Injected into every agent system prompt so LLMs fill the reasoning field first
_COT_INSTRUCTION = (
    "\n\nIMPORTANT: When producing JSON output, you MUST fill the 'reasoning' "
    "field FIRST, before any other field. Your reasoning should address: "
    "(1) what evidence you have, (2) what risks or uncertainties exist, "
    "(3) why your conclusion follows from the evidence."
)


console = Console(highlight=False, emoji_variant="text")
logger = logging.getLogger(__name__)

# Note: Retry settings are now managed via Config.


class AgentError(Exception):
    """Raised when an agent encounters a non-recoverable error."""


class BaseAgent(ABC):
    """Abstract base class for all ChemConsensus agents.

    Provides:
        - Unified LLM call interface supporting multiple providers
        - Automatic retry with exponential backoff on transient errors
        - JSON response parsing with markdown fence handling + json-repair fallback
        - Token usage tracking
        - Logging via rich console
        - Per-agent configuration resolution based on an `agent_key`

    Attributes:
        config (Config): Global system configuration.
        name (str): Human-readable name (e.g., 'Toxicologist').
        agent_key (str): Unique identifier used for looking up per-agent LLM 
            overrides in the environment (e.g., 'toxicologist').
        capabilities (list[str]): List of specialized domains this agent handles.
    """

    def __init__(self, config: Config, name: str = "Agent", agent_key: str | None = None, capabilities: list[str] | None = None):
        self.config = config
        self.name = name
        self.agent_key = agent_key or re.sub(r'[^\w\s]', '', name).strip().lower().replace(" ", "_")
        self.capabilities = capabilities or []
        self._client: Any = None
        # LLM client — owns token counters and all provider logic (Phase 2B)
        self._llm = LLMClient(config, log_fn=self.log)
        
        # Load physics engine configuration from Config (Robust Fallback)
        raw_physics = getattr(config, 'physics_engine', {})
        # Robustly handle MagicMock or string-based physics_engine configurations
        is_mock = "Mock" in str(type(raw_physics))
        
        if not raw_physics or isinstance(raw_physics, (str, bytes, os.PathLike)) or is_mock:
            try:
                from chemconsensus.tools.physics_manager import PhysicsManager
                self.physics_config = PhysicsManager().config
                # If it's a dict or a mock that contains dict data, try to merge it
                # In tests, a MagicMock(spec=Config).physics_engine might be a dict if assigned directly
                merged_data = None
                if isinstance(raw_physics, dict):
                    merged_data = raw_physics
                elif is_mock:
                    # Try to see if the mock has items (dict-like) or just a value
                    try:
                        if hasattr(raw_physics, 'items') or (hasattr(raw_physics, '__dict__') and raw_physics.__dict__):
                            merged_data = raw_physics
                    except Exception as probe_exc:
                        logger.debug("Physics config mock probe failed (expected in tests): %s", probe_exc)

                if merged_data:
                    self.physics_config.update(merged_data)
            except Exception as cfg_exc:
                logger.warning("PhysicsManager init failed, using empty config: %s", cfg_exc)
                self.physics_config = {}
        else:
            self.physics_config = raw_physics
        
        # Ensure path-related configs are strings (Fix for test_chaos_reliability)
        # We don't have a list of all path configs here, but we can ensure output_dir-like 
        # parameters in sub-classes are stringified. BaseAgent itself doesn't call os.makedirs(self.physics_config[...])
        # but we can add a helper for sub-classes.
        
        # Scientific Anchors (Mechanistic + Experimental)
        self.simulation_trajectory: list[dict[str, Any]] | None = None
        self.experimental_priors: dict[str, Any] | None = None

    # Token-counter properties delegate to LLMClient (backward-compatible read/write)
    @property
    def total_prompt_tokens(self) -> int:
        return self._llm.total_prompt_tokens

    @total_prompt_tokens.setter
    def total_prompt_tokens(self, value: int) -> None:
        self._llm.total_prompt_tokens = value

    @property
    def total_completion_tokens(self) -> int:
        return self._llm.total_completion_tokens

    @total_completion_tokens.setter
    def total_completion_tokens(self, value: int) -> None:
        self._llm.total_completion_tokens = value

    @property
    def total_tokens(self) -> int:
        return self._llm.total_tokens

    @total_tokens.setter
    def total_tokens(self, value: int) -> None:
        self._llm.total_tokens = value

    @property
    def api_calls(self) -> int:
        return self._llm.api_calls

    @api_calls.setter
    def api_calls(self, value: int) -> None:
        self._llm.api_calls = value

    async def _query_safety_guidelines(
        self,
        query: str,
        n_results: int = 3,
        source_filter: str | None = None,
    ) -> list[str]:
        """Query the safety_guidelines RAG collection (async-safe).

        This is a convenience wrapper around ``query_safety_guidelines`` that
        runs the blocking ChromaDB call in a thread-pool so it can be awaited
        from any agent's ``arun``.  Returns an empty list on import error or
        query failure so callers never need to guard against exceptions.

        P3-C: Uses ``reranked_query`` with synonym expansion and cross-encoder
        reranking when ``rag_synonym_expansion`` or ``rag_reranking_enabled``
        are set in config.
        """
        try:
            use_reranking = getattr(self.config, "rag_reranking_enabled", False)
            use_synonyms = getattr(self.config, "rag_synonym_expansion", True)

            if use_reranking or use_synonyms:
                from chemconsensus.tools.rag import reranked_query
                return await asyncio.to_thread(
                    reranked_query, query, n_results, source_filter,
                    rerank=use_reranking, expand_synonyms=use_synonyms,
                )

            from chemconsensus.tools.rag import query_safety_guidelines
            return await asyncio.to_thread(
                query_safety_guidelines, query, n_results, source_filter,
            )
        except Exception as exc:
            self.log(f"safety_guidelines query failed: {exc}")
            return []

    async def health_check(self) -> dict[str, Any]:
        """Return agent readiness status. Override in subclasses for custom checks.

        Returns:
            dict with at minimum ``{"status": "ok"|"degraded"|"unavailable", "agent": <key>}``.
        """
        return {"status": "ok", "agent": self.agent_key, "name": self.name}

    def log(self, message: str, style: str = "bold", event_type: str | None = None, payload: dict[str, Any] | None = None) -> None:
        """Log a message with the agent's name."""
        from rich.text import Text

        def _safe_console_print(text: Text) -> None:
            import sys

            encoding = (sys.stdout.encoding or "utf-8").lower()
            if encoding.startswith("gbk"):
                print(text.plain.encode("ascii", errors="replace").decode("ascii"))
                return
            try:
                console.print(text)
            except UnicodeEncodeError:
                print(text.plain.encode("ascii", errors="replace").decode("ascii"))

        log_text = Text()
        log_text.append(f"{self.name} ", style=style)
        log_text.append(message)
        _safe_console_print(log_text)
        if event_type and hasattr(self, '_status_callback') and self._status_callback:
            dispatch_status_callback(
                self._status_callback,
                {"type": event_type, "message": message, "agent": self.name, "payload": payload or {}},
                fallback_payload=message,
            )

    def _to_str(self, val: Any) -> str:
        """Robustly convert a value to a string, handling MagicMock and PathLike objects."""
        from chemconsensus.utils import to_str
        return to_str(val)

    def _get_agent_config(self) -> Any:
        """Resolve specific config for this agent instance."""
        return self.config.agent_overrides.get(self.agent_key, AgentConfig())

    def _get_async_openai_client(self, base_url: str | None = None, api_key: str | None = None) -> Any:
        """Get an async OpenAI-compatible client — delegates to LLMClient."""
        return self._llm._get_async_openai_client(base_url=base_url, api_key=api_key)

    def _format_priors(
        self,
        simulation_trajectory: list[dict[str, Any]] | None = None,
        experimental_priors: dict[str, Any] | None = None
    ) -> str:
        """Format scientific priors into a markdown block for prompts."""
        context_parts = []
        if simulation_trajectory:
            context_parts.append("\n### Mechanistic Priors (Physics Simulation Results)")
            for i, step in enumerate(simulation_trajectory):
                temp = step.get("temperature_c", "N/A")
                q_gen = step.get("q_gen_w", step.get("q_gen_W", "N/A"))
                context_parts.append(f"- Step {i+1}: Max Temp: {temp}°C, Heat Gen: {q_gen}W")
        
        if experimental_priors:
            context_parts.append("\n### Experimental Priors (Literature Mining)")
            params = experimental_priors.get("priors") or experimental_priors.get("extracted_parameters", {})
            for key, val in params.items():
                context_parts.append(f"- {key.replace('_', ' ').title()}: {val}")
            
            if "fidelity" in experimental_priors:
                context_parts.append(f"\n*Evidence Fidelity: {experimental_priors['fidelity']}*")

        if context_parts:
            context_parts.append("\nUse these physical and experimental values to anchor your safety critique.")
            return "\n".join(context_parts)
        return ""

    def _get_async_anthropic_client(self, base_url: str | None = None, api_key: str | None = None) -> Any:
        """Get an async Anthropic client — delegates to LLMClient."""
        return self._llm._get_async_anthropic_client(base_url=base_url, api_key=api_key)

    async def acall_llm(
        self,
        system_prompt: str,
        user_message: str,
        model: str | None = None,
        provider: Any | None = None,
        temperature: float | None = None,
        top_p: float | None = None,
        max_retries: int | None = None,
        simulation_trajectory: list[dict[str, Any]] | None = None,
        experimental_priors: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> str:
        """Unified async LLM call — resolves agent overrides, injects priors, delegates to LLMClient."""
        sim_traj = simulation_trajectory or kwargs.get("simulation_trajectory") or self.simulation_trajectory
        exp_pri = experimental_priors or kwargs.get("experimental_priors") or self.experimental_priors

        # P1-A: Inject CoT instruction so LLMs fill reasoning first
        system_prompt = f"{system_prompt}{_COT_INSTRUCTION}"

        # P2-C: Insert dynamic boundary between static prompt and per-request context
        priors_context = self._format_priors(sim_traj, exp_pri)
        if priors_context:
            system_prompt = f"{system_prompt}\n{DYNAMIC_BOUNDARY}\n{priors_context}"
        else:
            system_prompt = f"{system_prompt}\n{DYNAMIC_BOUNDARY}"

        override = self._get_agent_config()
        target_provider = provider or override.provider or self.config.provider
        target_model = model or override.model
        if not target_model:
            target_model = (
                self.config.safety_model
                or (
                    self.config.arbiter_model
                    if target_provider == LLMProvider.ANTHROPIC
                    else self.config.planner_model
                )
            )
        target_temp = temperature if temperature is not None else (override.temperature or 0.7)
        target_top_p = top_p if top_p is not None else (override.top_p if getattr(override, "top_p", None) is not None else getattr(self.config, "default_top_p", 1.0))
        target_url = self._to_str(override.base_url or self.config.base_url)
        target_key = self._to_str(override.api_key or self.config.api_key)
        resolved_retries = max_retries if max_retries is not None else self.config.llm_max_retries

        return await self._llm.acall(
            system_prompt=system_prompt,
            user_message=user_message,
            model=target_model,
            provider=target_provider,
            temperature=target_temp,
            top_p=target_top_p,
            max_retries=resolved_retries,
            base_url=target_url or None,
            api_key=target_key or None,
        )

    async def acall_openai(self, system_prompt: str, user_message: str, **kwargs) -> str:
        return await self.acall_llm(system_prompt, user_message, **kwargs)

    async def acall_anthropic(self, system_prompt: str, user_message: str, **kwargs) -> str:
        return await self.acall_llm(system_prompt, user_message, **kwargs)

    @staticmethod
    def parse_json_response(text: str) -> dict[str, Any]:
        """Extract and parse JSON from an LLM response."""
        cleaned = text.strip()
        if cleaned.startswith("```"):
            first_newline = cleaned.find("\n")
            if first_newline != -1:
                last_fence = cleaned.rfind("```")
                if last_fence > first_newline:
                    cleaned = cleaned[first_newline + 1 : last_fence].strip()

        if not cleaned.startswith("{"):
            start = cleaned.find("{")
            if start != -1:
                depth = 0
                for i, ch in enumerate(cleaned[start:], start=start):
                    if ch == "{":
                        depth += 1
                    elif ch == "}":
                        depth -= 1
                        if depth == 0:
                            cleaned = cleaned[start : i + 1]
                            break
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            pass

        try:
            repaired = repair_json(cleaned, return_objects=True)
            if isinstance(repaired, dict):
                return repaired
        except Exception as repair_exc:
            logger.debug("repair_json(cleaned) failed, trying full text: %s", repair_exc)

        try:
            repaired = repair_json(text.strip(), return_objects=True)
            if isinstance(repaired, dict):
                return repaired
        except Exception as repair_exc:
            logger.debug("repair_json(text) failed, all JSON parse attempts exhausted: %s", repair_exc)

        raise AgentError(f"Failed to parse JSON from LLM response. Text: {text[:500]}")

    async def acall_multimodal_llm(
        self,
        system_prompt: str,
        user_message: str,
        frames_b64: list[str] | None = None,
        video_path: str | None = None,
        audio_path: str | None = None,
        model: str | None = None,
        provider: LLMProvider | None = None,
        temperature: float = 0.0,
        top_p: float | None = None,
        max_retries: int | None = None,
        sif: float = 0.5,
        simulation_trajectory: list[dict[str, Any]] | None = None,
        experimental_priors: dict[str, Any] | None = None,
    ) -> str:
        """Unified async multimodal LLM call — delegates to LLMClient."""
        priors_context = self._format_priors(simulation_trajectory, experimental_priors)
        if priors_context:
            system_prompt = f"{system_prompt}\n\n{priors_context}"

        target_provider = provider or self.config.provider
        target_model = model or getattr(self.config, "vision_model", None)
        target_retries = max_retries if max_retries is not None else self.config.llm_max_retries

        return await self._llm.acall_multimodal(
            system_prompt=system_prompt,
            user_message=user_message,
            provider=target_provider,
            model=target_model,
            temperature=temperature,
            top_p=top_p if top_p is not None else getattr(self.config, "default_top_p", 1.0),
            max_retries=target_retries,
            frames_b64=frames_b64,
            video_path=video_path,
            audio_path=audio_path,
        )

    def render_prompt(self, template_str: str, context: dict[str, Any]) -> str:
        return Template(template_str).render(context)

    def select_prompt_mode(self, environment: EnvironmentContext | None = None) -> str:
        if not environment: return "full"
        if environment.safety_tier == SafetyTier.ACADEMIC: return "lite"
        if environment.is_master_researcher and environment.safety_tier != SafetyTier.RESEARCH: return "lite"
        return "full"

    def get_capabilities(self) -> list[str]: 
        """Return the domains/capabilities of this agent."""
        return self.capabilities

    @abstractmethod
    async def arun(self, *args: Any, **kwargs: Any) -> Any: ...
