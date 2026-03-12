"""Multi-Channel Escalation Notifier - Pushing alerts to mobile devices.

This module handles the dispatch of critical safety escalations to various
channels including PushPlus, Enterprise WeChat (WeCom), and Generic Webhooks.
"""

import logging
import requests
from chemconsensus import constants
from chemconsensus.config import Config

logger = logging.getLogger(__name__)

class WeChatNotifier:
    """Dispatches safety escalations directly to WeChat or similar Webhooks."""
    
    def __init__(
        self, 
        config: Config,
        webhook_url: str | None = None,
        corpid: str | None = None,
        corpsecret: str | None = None,
        agentid: str | None = None,
        pushplus_token: str | None = None
    ):
        """Initialize the dispatcher.
        
        Args:
            webhook_url: Optional URL (ServerChan SendKey or WeCom Bot URL).
            corpid: Enterprise WeChat ID.
            corpsecret: Enterprise WeChat App Secret.
            agentid: Enterprise WeChat App ID.
            pushplus_token: PushPlus individual token.
        """
        self.webhook_url = webhook_url
        self.corpid = corpid
        self.corpsecret = corpsecret
        self.agentid = agentid
        self.pushplus_token = pushplus_token
        self.config = config

    def _get_wecom_access_token(self) -> str | None:
        """Fetch a fresh access token using corpid and corpsecret."""
        if not self.corpid or not self.corpsecret:
            return None
        try:
            url = f"{self.config.wecom_token_url}?corpid={self.corpid}&corpsecret={self.corpsecret}"
            response = requests.get(url, timeout=constants.DEFAULT_NOTIFIER_TIMEOUT)
            response.raise_for_status()
            data = response.json()
            return data.get("access_token")
        except Exception as e:
            logger.error(f"Failed to get WeCom access token: {e}")
            return None

    def dispatch_alert(self, markdown_report: str) -> bool:
        """Send the formatted report.
        
        Tries PushPlus first (Free individual), 
        then Enterprise WeChat App, 
        then falls back to Webhook URL.
        """
        # 1. Try PushPlus (Simplest for individual users without Enterprise WeChat)
        if self.pushplus_token:
            try:
                url = self.config.pushplus_url
                payload = {
                    "token": self.pushplus_token,
                    "title": constants.NOTIF_TITLE,
                    "content": markdown_report,
                    "template": "markdown"
                }
                response = requests.post(url, json=payload, timeout=constants.DEFAULT_NOTIFIER_TIMEOUT)
                response.raise_for_status()
                logger.info(constants.NOTI_LOG_SUCCESS)
                return constants.LITERAL_TRUE
            except Exception as e:
                logger.error(f"PushPlus dispatch failed: {e}")

        # 2. Try Enterprise App API (Wecomchan style)
        access_token = self._get_wecom_access_token()
        if access_token and self.agentid:
            try:
                url = f"{self.config.wecom_push_url}?access_token={access_token}"
                payload = {
                    "touser": "@all",
                    "agentid": self.agentid,
                    "msgtype": "markdown",
                    "markdown": {"content": markdown_report},
                    "duplicate_check_interval": constants.WECOM_DUPLICATE_CHECK_INTERVAL_S
                }
                response = requests.post(url, json=payload, timeout=constants.DEFAULT_NOTIFIER_TIMEOUT)
                response.raise_for_status()
                logger.info(constants.NOTI_LOG_WECOM_SUCCESS)
                return constants.LITERAL_TRUE
            except Exception as e:
                logger.error(f"WeCom App dispatch failed: {e}")

        # 3. Fallback to Webhook URL (ServerChan / WeCom Bot)
        if not self.webhook_url:
            from rich.console import Console
            console = Console()
            console.print("[dim yaml]No valid notification channel configured. Suppressing alert...[/dim yaml]")
            return constants.LITERAL_FALSE
            
        try:
            if constants.SERVERCHAN_HOST in self.webhook_url:
                # ServerChan format
                payload = {
                    "title": constants.NOTIF_TITLE,
                    "desp": markdown_report
                }
                response = requests.post(self.webhook_url, data=payload, timeout=constants.DEFAULT_NOTIFIER_TIMEOUT)
            else:
                # Standard Group Bot Webhook format
                payload = {
                    "msgtype": "markdown",
                    "markdown": {"content": markdown_report}
                }
                response = requests.post(self.webhook_url, json=payload, timeout=constants.DEFAULT_NOTIFIER_TIMEOUT)
            
            response.raise_for_status()
            logger.info(constants.NOTI_LOG_WEBHOOK_SUCCESS)
            return constants.LITERAL_TRUE
        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to dispatch alert via Webhook: {e}")
            return constants.LITERAL_FALSE
