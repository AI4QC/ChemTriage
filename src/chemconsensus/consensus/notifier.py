"""External Notification Dispatcher for ChemConsensus.

Handles real-time alerts to human supervisors via WeChat, 
enterprise webhooks, and push notification services.
"""

from __future__ import annotations

import logging
from typing import Any
from chemconsensus.iot.notifier import WeChatNotifier
from chemconsensus.models.schemas import ConsensusResult

logger = logging.getLogger(__name__)

class AlertDispatcher:
    """Manages multi-channel safety alerts."""

    def __init__(self, config: Any, notifier: WeChatNotifier | None = None):
        self.config = config
        self.notifier = notifier or self._init_notifier()

    def _init_notifier(self) -> WeChatNotifier | None:
        """Initialize WeChat notifier if credentials are in config."""
        c = self.config
        if c.wechat_webhook_url or (c.wecom_corpid and c.wecom_corpsecret and c.wecom_agentid) or c.pushplus_token:
            return WeChatNotifier(
                config=c,
                webhook_url=c.wechat_webhook_url,
                corpid=c.wecom_corpid,
                corpsecret=c.wecom_corpsecret,
                agentid=c.wecom_agentid,
                pushplus_token=c.pushplus_token
            )
        return None

    async def dispatch_escalation(self, result: ConsensusResult):
        """Send urgent alerts for escalated plans."""
        if not self.notifier:
            logger.warning("No notification provider configured. Alerts will only be logged.")
            return

        try:
            import asyncio
            # Format report into markdown for the notifier
            report_md = result.format_markdown() if hasattr(result, 'format_markdown') else str(result)
            await asyncio.to_thread(self.notifier.dispatch_alert, report_md)
            logger.info("Escalation alert dispatched successfully.")
        except Exception as e:
            logger.error(f"Failed to dispatch escalation alert: {e}")
