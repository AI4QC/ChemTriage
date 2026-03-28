from pathlib import Path

from chemconsensus.config import Config
from chemconsensus.gui.helpers import (
    build_runtime_components,
    extract_template_description,
    find_agent_report,
    get_authorization_message,
    get_decision_banner,
    get_template_dir,
)
from chemconsensus.models.schemas import ConsensusDecision, RiskLevel, SafetyReport


def test_get_template_dir_prefers_env(monkeypatch):
    monkeypatch.setenv("CHEMCONSENSUS_DATA_DIR", "/tmp/chem-data")
    template_dir = get_template_dir(Path("/ignored"))
    assert template_dir == Path("/tmp/chem-data/templates")


def test_get_template_dir_falls_back_to_project_root(monkeypatch, tmp_path):
    monkeypatch.delenv("CHEMCONSENSUS_DATA_DIR", raising=False)
    template_dir = get_template_dir(tmp_path)
    assert template_dir == tmp_path / "data" / "templates"


def test_build_runtime_components_respects_toggles():
    config = Config()
    gateway, notifier = build_runtime_components(config, iot_enabled=False, notifier_enabled=False)
    assert gateway is None
    assert notifier is None


def test_build_runtime_components_builds_notifier_when_configured():
    config = Config(wechat_webhook_url="https://example.com/webhook")
    gateway, notifier = build_runtime_components(config, iot_enabled=True, notifier_enabled=True)
    assert gateway is not None
    assert notifier is not None


def test_get_decision_banner_distinguishes_reject():
    assert get_decision_banner(ConsensusDecision.APPROVE) == ("success", "APPROVED")
    assert get_decision_banner(ConsensusDecision.REJECT) == ("error", "REJECTED")
    assert get_decision_banner(ConsensusDecision.ESCALATE) == ("warning", "ESCALATED")


def test_find_agent_report_matches_agent_key():
    reports = [
        SafetyReport(agent_name="Engineer", agent_key="chemical_engineer", overall_risk=RiskLevel.LOW, issues=[], is_safe=True, summary="eng"),
        SafetyReport(agent_name="Toxicologist", agent_key="toxicologist", overall_risk=RiskLevel.LOW, issues=[], is_safe=True, summary="tox"),
    ]
    report = find_agent_report(reports, "tox")
    assert report is not None
    assert report.agent_key == "toxicologist"


def test_extract_template_description_prefers_known_keys():
    assert extract_template_description({"Description": "Primary"}) == "Primary"
    assert extract_template_description({"step": "Fallback"}) == "Fallback"
    assert extract_template_description({"foo": "Bar"}) == "Bar"


def test_get_authorization_message_matches_gateway_state():
    assert get_authorization_message(True, True, True) == ("success", "Signals dispatched: Physical handshake and human notification.")
    assert get_authorization_message(False, False, False)[0] == "info"
    assert get_authorization_message(True, False, False)[0] == "warning"
