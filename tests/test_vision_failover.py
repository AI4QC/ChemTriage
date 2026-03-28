"""Tests for VisionGuard agent failover — API errors and JSON parse failures."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from chemconsensus.agents.vision_guard import VisionGuardAgent
from chemconsensus.models.schemas import (
    RiskLevel, SafetyReport, SynthesisPlan, SynthesisStep, EnvironmentContext,
)


def _make_config():
    config = MagicMock()
    config.api_key = "test-key"
    config.base_url = "https://api.test.com"
    config.provider = MagicMock()
    config.provider.value = "openai"
    config.agent_overrides = {}
    config.prompts = {}
    config.vision_model = "gpt-4o"
    config.vision_provider = None
    return config


def _make_plan():
    return SynthesisPlan(
        title="Test Synthesis",
        objective="Test",
        steps=[SynthesisStep(
            step_number=1, description="Mix", reagents=[], equipment=[],
            temperature="25C", duration="1h", safety_notes="",
        )],
        all_reagents=[],
        all_equipment=[],
    )


def _make_environment(**kwargs):
    defaults = dict(
        vision_video_frames_b64=["base64frame1"],
        vision_audio_path=None,
    )
    defaults.update(kwargs)
    return EnvironmentContext(**defaults)


class TestVisionFailover:
    @pytest.mark.asyncio
    async def test_api_fatal_error_returns_high_risk(self):
        """When acall_multimodal_llm raises, VisionGuard should return HIGH risk SafetyReport."""
        config = _make_config()
        agent = VisionGuardAgent(config)

        with patch.object(agent, "acall_multimodal_llm", side_effect=Exception("Connection timeout")):
            result = await agent.arun(
                plan=_make_plan(),
                environment=_make_environment(),
            )

        assert isinstance(result, SafetyReport)
        assert result.overall_risk == RiskLevel.HIGH
        assert result.is_safe is False
        assert result.confidence_score == 0.0
        assert any("API Fatal Error" in i.description for i in result.issues)

    @pytest.mark.asyncio
    async def test_json_parse_error_fallback(self):
        """When LLM returns unparseable JSON, VisionGuard should use fallback dict."""
        config = _make_config()
        agent = VisionGuardAgent(config)

        with patch.object(agent, "acall_multimodal_llm", return_value="NOT VALID JSON {{{"):
            result = await agent.arun(
                plan=_make_plan(),
                environment=_make_environment(),
            )

        assert isinstance(result, SafetyReport)
        # Fallback sets compliant=False → should have violation issues
        assert len(result.issues) >= 1

    @pytest.mark.asyncio
    async def test_no_visual_feed_returns_safe(self):
        """When no frames/video/audio available, should return LOW risk passthrough."""
        config = _make_config()
        agent = VisionGuardAgent(config)

        env = EnvironmentContext(
            vision_video_frames_b64=None,
            vision_audio_path=None,
        )

        result = await agent.arun(
            plan=_make_plan(),
            environment=env,
        )

        assert isinstance(result, SafetyReport)
        assert result.overall_risk == RiskLevel.LOW
        assert result.is_safe is True

    @pytest.mark.asyncio
    async def test_compliant_response_returns_safe(self):
        """When VLM reports compliant, should return LOW risk."""
        config = _make_config()
        agent = VisionGuardAgent(config)

        compliant_json = '{"compliant": true, "violations": [], "reasoning": "All clear."}'
        with patch.object(agent, "acall_multimodal_llm", return_value=compliant_json):
            result = await agent.arun(
                plan=_make_plan(),
                environment=_make_environment(),
            )

        assert isinstance(result, SafetyReport)
        assert result.is_safe is True
