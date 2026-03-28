"""Helper utilities for the Streamlit governance dashboard."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable

from chemconsensus.config import Config
from chemconsensus.iot.gateway import MockMQTTGateway
from chemconsensus.iot.notifier import WeChatNotifier
from chemconsensus.models.schemas import ConsensusDecision


def get_template_dir(project_root: Path | None = None) -> Path:
    """Resolve the template storage directory for the dashboard."""
    env_dir = os.environ.get("CHEMCONSENSUS_DATA_DIR")
    if env_dir:
        base_dir = Path(env_dir)
    else:
        base_dir = (project_root or Path(__file__).resolve().parents[3]) / "data"
    return base_dir / "templates"


def build_runtime_components(
    config: Config,
    iot_enabled: bool,
    notifier_enabled: bool,
) -> tuple[MockMQTTGateway | None, WeChatNotifier | None]:
    """Build optional runtime integrations based on sidebar toggles."""
    gateway = MockMQTTGateway() if iot_enabled else None

    notifier: WeChatNotifier | None = None
    has_notifier_config = bool(
        config.wechat_webhook_url
        or (config.wecom_corpid and config.wecom_corpsecret and config.wecom_agentid)
        or config.pushplus_token
    )
    if notifier_enabled and has_notifier_config:
        notifier = WeChatNotifier(
            config=config,
            webhook_url=config.wechat_webhook_url,
            corpid=config.wecom_corpid,
            corpsecret=config.wecom_corpsecret,
            agentid=config.wecom_agentid,
            pushplus_token=config.pushplus_token,
        )

    return gateway, notifier


def get_decision_banner(decision: ConsensusDecision) -> tuple[str, str]:
    """Return the Streamlit message style and label for a decision."""
    if decision == ConsensusDecision.APPROVE:
        return "success", "APPROVED"
    if decision == ConsensusDecision.REJECT:
        return "error", "REJECTED"
    return "warning", "ESCALATED"


def find_agent_report(reports: Iterable[object], *keywords: str) -> object | None:
    """Find the first report whose agent key/name matches any keyword."""
    lowered_keywords = [keyword.lower() for keyword in keywords]
    for report in reports:
        haystack = " ".join(
            str(part).lower()
            for part in (getattr(report, "agent_key", ""), getattr(report, "agent_name", ""))
            if part
        )
        if any(keyword in haystack for keyword in lowered_keywords):
            return report
    return None


def extract_template_description(step: object) -> str:
    """Extract a human-readable description from a stored template step."""
    if isinstance(step, dict):
        if "Description" in step:
            return str(step["Description"])
        if "step" in step:
            return str(step["step"])
        for key in ("description", "text", "title"):
            if key in step:
                return str(step[key])
        if step:
            return str(next(iter(step.values())))
    return str(step)


def get_authorization_message(iot_enabled: bool, notifier_enabled: bool, gateway_available: bool) -> tuple[str, str]:
    """Return the banner pair shown after manual authorization."""
    if gateway_available:
        notify_text = " and human notification" if notifier_enabled else ""
        return (
            "success",
            f"Signals dispatched: Physical handshake{notify_text}.",
        )
    if iot_enabled:
        return (
            "warning",
            "IoT was enabled, but no gateway was available, so no physical signal was dispatched.",
        )
    return (
        "info",
        "Manual authorization recorded. IoT execution is disabled, so no physical signal was dispatched.",
    )
