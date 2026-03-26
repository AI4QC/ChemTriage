"""Protocol Builder — Fluent API for constructing ConsensusProtocol instances.

Replaces the 15-parameter __init__ with a step-by-step builder that validates
component dependencies and provides sensible defaults for lab deployment.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from chemconsensus.config import Config
    from chemconsensus.agents.base import BaseAgent
    from chemconsensus.iot.gateway import BaseIoTGateway
    from chemconsensus.iot.notifier import WeChatNotifier

logger = logging.getLogger(__name__)


class ProtocolBuilder:
    """Fluent builder for ConsensusProtocol instances.

    Usage:
        protocol = (
            ProtocolBuilder(config)
            .with_demo_mode(True)
            .with_diversity_policy("ensemble")
            .with_iot_gateway(my_gateway)
            .build()
        )
    """

    def __init__(self, config: Config):
        self._config = config
        self._demo_mode: bool = False
        self._safety_committee: list[BaseAgent] | None = None
        self._iot_gateway: BaseIoTGateway | None = None
        self._notifier: WeChatNotifier | None = None
        self._diversity_policy: str = "ensemble"

    def with_demo_mode(self, demo: bool = True) -> ProtocolBuilder:
        """Enable demo mode (mock LLM responses)."""
        self._demo_mode = demo
        return self

    def with_safety_committee(self, committee: list[BaseAgent]) -> ProtocolBuilder:
        """Override the default safety committee with custom agents."""
        self._safety_committee = committee
        return self

    def with_iot_gateway(self, gateway: BaseIoTGateway) -> ProtocolBuilder:
        """Attach an IoT gateway for hardware handshake."""
        self._iot_gateway = gateway
        return self

    def with_notifier(self, notifier: WeChatNotifier) -> ProtocolBuilder:
        """Attach a WeChat/notification service."""
        self._notifier = notifier
        return self

    def with_diversity_policy(self, policy: str) -> ProtocolBuilder:
        """Set the agent diversity policy ('ensemble', 'random', 'fixed')."""
        self._diversity_policy = policy
        return self

    def build(self) -> Any:
        """Construct the ConsensusProtocol with validated configuration.

        Returns:
            ConsensusProtocol: Fully initialized protocol instance.
        """
        from chemconsensus.consensus.protocol import ConsensusProtocol

        logger.info(
            "Building ConsensusProtocol: demo=%s, diversity=%s, iot=%s",
            self._demo_mode,
            self._diversity_policy,
            self._iot_gateway is not None,
        )

        return ConsensusProtocol(
            config=self._config,
            demo_mode=self._demo_mode,
            safety_committee=self._safety_committee,
            iot_gateway=self._iot_gateway,
            notifier=self._notifier,
            diversity_policy=self._diversity_policy,
        )

from dataclasses import dataclass
from chemconsensus.models.schemas import RiskLevel, SafetyReport

@dataclass
class SafetyScoreCard:
    """Deterministic numerical scoring matrix for hard redlines and HITL interception.
    
    Eliminates reliance on pure LLM text analysis for arbiter final decisions.
    Assigns numerical weights: CRITICAL=5, HIGH=3, MEDIUM=1.
    """
    max_critical: int = 0
    max_high: int = 1
    max_total_score: int = 5
    
    def evaluate(self, report: SafetyReport) -> tuple[bool, str]:
        """Evaluate a safety report against deterministic thresholds.
        
        Returns:
            (is_approved, reason/hitl_prompt)
        """
        if not report or not report.issues:
            return True, "No issues detected. Score: 0/5."
            
        c_count = sum(1 for i in report.issues if i.risk_level == RiskLevel.CRITICAL)
        h_count = sum(1 for i in report.issues if i.risk_level == RiskLevel.HIGH)
        m_count = sum(1 for i in report.issues if i.risk_level == RiskLevel.MEDIUM)
        
        total_score = (c_count * 5) + (h_count * 3) + (m_count * 1)
        
        if c_count > self.max_critical:
            return False, f"[HITL REQUIRED] Hard Redline: {c_count} CRITICAL issues > limit of {self.max_critical}."
        if h_count > self.max_high:
            return False, f"[HITL REQUIRED] Hard Redline: {h_count} HIGH issues > limit of {self.max_high}."
        if total_score > self.max_total_score:
            return False, f"[HITL REQUIRED] Hard Redline: Total risk score {total_score} > limit of {self.max_total_score}."
            
        return True, f"Deterministic check passed. Score: {total_score}/{self.max_total_score}."

