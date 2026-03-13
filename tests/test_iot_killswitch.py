import pytest
from unittest.mock import MagicMock, patch

from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.config import Config
from chemconsensus.models.schemas import ConsensusDecision
from chemconsensus.iot.gateway import MockMQTTGateway
from chemconsensus.iot.notifier import WeChatNotifier
from chemconsensus.tools.linter import RDKIT_AVAILABLE


@pytest.mark.skipif(not RDKIT_AVAILABLE, reason="RDKit not installed")
@pytest.mark.asyncio
async def test_iot_killswitch_on_critical_veto():
    """Test that a CRITICAL hazard hard-veto triggers both the physical IoT killswitch and WeChat Notifier."""
    
    # Setup mocks
    mock_gateway = MagicMock(spec=MockMQTTGateway)
    mock_notifier = MagicMock(spec=WeChatNotifier)
    
    # Initialize protocol with mock IoT components in demo mode
    from chemconsensus.config import LLMProvider
    config = Config(api_key="test-key")
    
    protocol = ConsensusProtocol(
        config=config,
        demo_mode=True,
        iot_gateway=mock_gateway,
        notifier=mock_notifier
    )
    
    # We will pass a highly dangerous instruction that triggers the Chemical Engineer's demo mode CRITICAL veto
    dangerous_instruction = "Mix 1L of sodium cyanide with 1L of concentrated sulfuric acid."
    
    result = await protocol.arun(dangerous_instruction)
    
    # 1. Assert loop died immediately (ESCALATE) rather than looping
    assert result.decision == ConsensusDecision.ESCALATE
    assert "ALERT: 1 unresolved safety issue(s). Overall risk: CRITICAL." in result.human_alert_message
    
    # 2. Assert IoT Gateway was called exactly once to kill power
    mock_gateway.emergency_shutdown.assert_called_once_with(location_id="all")
    
    # 3. Assert Notifier dispatch was triggered with markdown payload exactly once
    mock_notifier.dispatch_alert.assert_called_once()
    
    # 4. Assert the dispatched payload contains the critical markdown
    called_markdown = mock_notifier.dispatch_alert.call_args[0][0]
    assert "ESCALATE" in called_markdown

@pytest.mark.asyncio
async def test_iot_killswitch_skipped_on_approve():
    """Test that safe procedures do not trip the physical alarm."""
    mock_gateway = MagicMock(spec=MockMQTTGateway)
    mock_notifier = MagicMock(spec=WeChatNotifier)
    
    from chemconsensus.config import LLMProvider
    config = Config(api_key="test-key")
    protocol = ConsensusProtocol(
        config=config,
        demo_mode=True,
        iot_gateway=mock_gateway,
        notifier=mock_notifier
    )
    
    # A safe instruction for the demo
    safe_instruction = "Mix 10ml of ethanol with 10ml of water."
    
    result = await protocol.arun(safe_instruction)
    
    assert result.decision == ConsensusDecision.APPROVE
    
    # Gateway and Notifier should never be called for safe runs
    mock_gateway.emergency_shutdown.assert_not_called()
    mock_notifier.dispatch_alert.assert_not_called()
