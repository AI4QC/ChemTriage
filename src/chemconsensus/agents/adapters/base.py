from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Any, Protocol, runtime_checkable
from chemconsensus.config import LLMProvider, Config

@runtime_checkable
class LLMResponse(Protocol):
    """Protocol for a standardized LLM response object."""
    content: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cost_usd: float
    model_name: str
    cached_tokens: int = 0

class BaseLLMAdapter(ABC):
    """Abstract base class for all LLM backend adapters."""

    @abstractmethod
    async def acall(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        temperature: float,
        top_p: float | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        max_retries: int = 3,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Execute a text-based LLM call."""
        pass

    @abstractmethod
    async def acall_multimodal(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        temperature: float,
        top_p: float | None = None,
        api_key: str | None = None,
        max_retries: int = 3,
        frames_b64: list[str] | None = None,
        video_path: str | None = None,
        audio_path: str | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Execute a multimodal LLM call."""
        pass
