import logging
import requests

logger = logging.getLogger(__name__)

class WeChatNotifier:
    """Dispatches safety escalations directly to WeChat or similar Webhooks."""
    
    def __init__(self, webhook_url: str | None = None):
        """Initialize the webhook dispatcher.
        
        Args:
            webhook_url: Optional URL (e.g., ServerChan SendKey, WeCom Bot URL).
        """
        self.webhook_url = webhook_url
        
    def dispatch_alert(self, markdown_report: str) -> bool:
        """Send the formatted report via HTTP POST.
        
        If webhook_url is None, it falls back to gracefully printing to console
        without crashing the system.
        
        Args:
            markdown_report: Detailed safety escalation string.
            
        Returns:
            bool: True if dispatch succeeded.
        """
        if not self.webhook_url:
            from rich.console import Console
            console = Console()
            console.print("[dim yaml]No Webhook URL configured. Suppressing WeChat notification...[/dim yaml]")
            return False
            
        try:
            if "sctapi.ftqq.com" in self.webhook_url:
                # ServerChan payload format requires form data (title and desp)
                payload = {
                    "title": "🚨 ChemConsensus 危急阻断警报",
                    "desp": markdown_report
                }
                # Add timeout to ensure it doesn't block the main thread indefinitely
                response = requests.post(self.webhook_url, data=payload, timeout=5.0)
            else:
                # Standard WeCom / Enterprise WeChat JSON payload format
                payload = {
                    "msgtype": "markdown",
                    "markdown": {
                        "content": markdown_report
                    }
                }
                response = requests.post(self.webhook_url, json=payload, timeout=5.0)
            response.raise_for_status()
            logger.info("Successfully dispatched WeChat alert.")
            return True
        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to dispatch WeChat alert: {e}")
            return False
