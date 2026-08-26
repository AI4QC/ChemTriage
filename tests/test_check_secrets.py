"""The secret scanner separates environment assignments from code constants."""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from check_secrets import scan_line  # noqa: E402


def test_non_secret_python_key_constant_is_allowed() -> None:
    assert scan_line(
        Path("scripts/example.py"), 1,
        'SCOPE_KEY = "scope_limited_description"',
    ) == []


def test_high_entropy_shell_api_key_assignment_is_rejected() -> None:
    findings = scan_line(
        Path("scripts/example.sh"), 1,
        "LLM_API_KEY=abcdefghijklmnopqrstuv1234567890",
    )

    assert [finding.rule for finding in findings] == ["env_secret_assignment"]
