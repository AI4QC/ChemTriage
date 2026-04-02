"""Tool Risk Classifier (P2-A).

Static and pattern-based risk classification for tool calls, inspired by
AI assistant's ``bashSecurity.ts`` AST-based command validation.

The classifier provides:
  - A static risk map for known tools
  - Pattern-based classification for sandbox shell commands
  - Configurable overrides via constructor
"""

from __future__ import annotations

import re
from typing import Any

from chemconsensus.models.schemas import RiskLevel

# Default static risk map for known tool operations
DEFAULT_TOOL_RISK_MAP: dict[str, RiskLevel] = {
    # Safe: read-only, public data
    "pubchem_search": RiskLevel.LOW,
    "pubchem_lookup": RiskLevel.LOW,
    "rag_query": RiskLevel.LOW,
    "rag_query_safety_guidelines": RiskLevel.LOW,
    "smiles_resolve": RiskLevel.LOW,
    "smiles_validate": RiskLevel.LOW,
    "thermo_lookup": RiskLevel.LOW,
    "stoichiometry_check": RiskLevel.LOW,
    "qspr_predict": RiskLevel.LOW,
    "redundancy_check": RiskLevel.LOW,
    # Medium: computed results, sandbox execution
    "sandbox_run": RiskLevel.MEDIUM,
    "surrogate_predict": RiskLevel.MEDIUM,
    "supplier_search": RiskLevel.MEDIUM,
    "safety_crawl": RiskLevel.MEDIUM,
    "noise_inject": RiskLevel.MEDIUM,
    # High: modifies persistent state
    "inventory_update": RiskLevel.HIGH,
    "rag_add_document": RiskLevel.HIGH,
    "rag_remove_documents": RiskLevel.HIGH,
    "config_write": RiskLevel.HIGH,
    "db_write": RiskLevel.HIGH,
    # Critical: real-world physical effects or irreversible actions
    "iot_dispatch": RiskLevel.CRITICAL,
    "iot_abort": RiskLevel.CRITICAL,
    "iot_modulate_feed": RiskLevel.CRITICAL,
    "db_drop": RiskLevel.CRITICAL,
    "db_migrate": RiskLevel.CRITICAL,
}

# Shell command patterns that indicate elevated risk
_DANGEROUS_COMMAND_PATTERNS: list[tuple[re.Pattern[str], RiskLevel]] = [
    # Critical: destructive or privilege-escalating commands
    (re.compile(r"\brm\s+(-[a-zA-Z]*[rf]|--force|--recursive)", re.I), RiskLevel.CRITICAL),
    (re.compile(r"\bsudo\b", re.I), RiskLevel.CRITICAL),
    (re.compile(r"\bchmod\s+[0-7]*7", re.I), RiskLevel.CRITICAL),
    (re.compile(r"\bcurl\s.*\|\s*(ba)?sh", re.I), RiskLevel.CRITICAL),
    (re.compile(r"\bwget\s.*\|\s*(ba)?sh", re.I), RiskLevel.CRITICAL),
    (re.compile(r"\b(DROP|DELETE|TRUNCATE)\s+(TABLE|DATABASE)", re.I), RiskLevel.CRITICAL),
    (re.compile(r"\bdd\s+", re.I), RiskLevel.CRITICAL),
    (re.compile(r"\bmkfs\b", re.I), RiskLevel.CRITICAL),
    (re.compile(r">\s*/dev/sd[a-z]", re.I), RiskLevel.CRITICAL),
    # High: network access, package installation, file writes
    (re.compile(r"\b(pip|pip3)\s+install\b", re.I), RiskLevel.HIGH),
    (re.compile(r"\bcurl\b", re.I), RiskLevel.HIGH),
    (re.compile(r"\bwget\b", re.I), RiskLevel.HIGH),
    (re.compile(r"\bgit\s+push\b", re.I), RiskLevel.HIGH),
    (re.compile(r"\bgit\s+reset\s+--hard\b", re.I), RiskLevel.HIGH),
    # Medium: general execution
    (re.compile(r"\bpython[23]?\b", re.I), RiskLevel.MEDIUM),
    (re.compile(r"\bnode\b", re.I), RiskLevel.MEDIUM),
]


class ToolRiskClassifier:
    """Classifies tool calls by risk level.

    Uses a static map for named tools and pattern matching for shell commands.
    Overrides can be provided at construction time.
    """

    def __init__(self, overrides: dict[str, RiskLevel] | None = None) -> None:
        self._risk_map = dict(DEFAULT_TOOL_RISK_MAP)
        if overrides:
            self._risk_map.update(overrides)

    def classify(self, tool_name: str, args: dict[str, Any] | None = None) -> RiskLevel:
        """Classify a tool call by its registered name.

        Falls back to MEDIUM for unknown tools.
        """
        return self._risk_map.get(tool_name, RiskLevel.MEDIUM)

    def classify_sandbox_command(self, command: str) -> RiskLevel:
        """Classify a shell command by pattern matching.

        Returns the highest risk level matched, or LOW if no patterns match.
        """
        highest = RiskLevel.LOW
        risk_order = [RiskLevel.LOW, RiskLevel.MEDIUM, RiskLevel.HIGH, RiskLevel.CRITICAL]

        for pattern, level in _DANGEROUS_COMMAND_PATTERNS:
            if pattern.search(command):
                if risk_order.index(level) > risk_order.index(highest):
                    highest = level

        return highest
