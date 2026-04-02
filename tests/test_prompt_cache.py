"""Tests for Pattern 7: Prompt Caching State Machine."""

from __future__ import annotations

import pytest

from chemconsensus.agents.prompt_cache import (
    DYNAMIC_BOUNDARY,
    PromptCacheManager,
)
from chemconsensus.config import Config, LLMProvider


@pytest.fixture
def config():
    return Config(prompt_cache_enabled=True)


@pytest.fixture
def manager(config):
    return PromptCacheManager(config)


class TestSplitSystemPrompt:
    def test_split_with_boundary(self, manager):
        prompt = f"You are a safety expert.\n{DYNAMIC_BOUNDARY}\nContext: aspirin synthesis"
        frozen, dynamic = manager.split_system_prompt(prompt)
        assert frozen == "You are a safety expert."
        assert dynamic == "Context: aspirin synthesis"

    def test_split_without_boundary(self, manager):
        prompt = "You are a safety expert."
        frozen, dynamic = manager.split_system_prompt(prompt)
        assert frozen == "You are a safety expert."
        assert dynamic == ""

    def test_split_boundary_at_end(self, manager):
        prompt = f"Static instructions\n{DYNAMIC_BOUNDARY}\n"
        frozen, dynamic = manager.split_system_prompt(prompt)
        assert frozen == "Static instructions"
        assert dynamic == ""


class TestBuildCachedMessagesAnthropic:
    def test_anthropic_has_cache_control(self, manager):
        system = f"You are a chemist.\n{DYNAMIC_BOUNDARY}\nPriors: aspirin is safe"
        messages, extra = manager.build_cached_messages(system, "Check safety", LLMProvider.ANTHROPIC)

        # System message should be first with content blocks
        system_msg = messages[0]
        assert system_msg["role"] == "system"
        blocks = system_msg["content"]
        assert isinstance(blocks, list)

        # First block should have cache_control
        assert blocks[0]["cache_control"] == {"type": "ephemeral"}
        assert "chemist" in blocks[0]["text"]

        # Second block is dynamic, no cache_control
        assert len(blocks) == 2
        assert "cache_control" not in blocks[1]
        assert "aspirin" in blocks[1]["text"]

    def test_anthropic_without_boundary(self, manager):
        messages, _ = manager.build_cached_messages(
            "You are a chemist.", "Hello", LLMProvider.ANTHROPIC
        )
        system_msg = messages[0]
        blocks = system_msg["content"]
        assert len(blocks) == 1
        assert blocks[0]["cache_control"] == {"type": "ephemeral"}


class TestBuildCachedMessagesGeneric:
    def test_openai_no_cache_control(self, manager):
        system = f"You are a chemist.\n{DYNAMIC_BOUNDARY}\nPriors: data"
        messages, extra = manager.build_cached_messages(system, "Hello", LLMProvider.OPENAI)

        assert extra == {}
        system_msg = messages[0]
        assert system_msg["role"] == "system"
        assert isinstance(system_msg["content"], str)
        assert "chemist" in system_msg["content"]
        assert "data" in system_msg["content"]


class TestDisabled:
    def test_disabled_passes_through(self):
        config = Config(prompt_cache_enabled=False)
        mgr = PromptCacheManager(config)
        messages, extra = mgr.build_cached_messages(
            f"Static\n{DYNAMIC_BOUNDARY}\nDynamic", "Hello", LLMProvider.ANTHROPIC
        )
        # When disabled, plain messages — system content is a string
        assert messages[0]["role"] == "system"
        assert isinstance(messages[0]["content"], str)


class TestMicrocompact:
    def test_below_ttl(self, manager):
        assert not manager.should_microcompact(100.0)

    def test_above_ttl(self, manager):
        assert manager.should_microcompact(400.0)


class TestCacheStats:
    def test_stats_tracking(self):
        config = Config(prompt_cache_enabled=True)
        mgr = PromptCacheManager(config)

        # First call: no prior call time → miss
        mgr.build_cached_messages("System", "Hello", LLMProvider.ANTHROPIC)
        assert mgr.stats["cache_misses"] == 1

        # Second call: short gap → hit
        mgr.build_cached_messages("System", "World", LLMProvider.ANTHROPIC)
        assert mgr.stats["cache_hits"] == 1
