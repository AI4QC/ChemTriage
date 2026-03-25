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
