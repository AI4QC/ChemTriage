"""Lightweight repository secret scanner used by pre-commit and CI."""

from __future__ import annotations

import argparse
import math
import re
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

MAX_FILE_BYTES = 5_000_000
SKIP_DIRS = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".venv",
    "__pycache__",
    "env",
    "venv",
}
SKIP_SUFFIXES = {
    ".bin",
    ".bmp",
    ".db",
    ".gif",
    ".ico",
    ".jpeg",
    ".jpg",
    ".mp4",
    ".pdf",
    ".png",
    ".sqlite",
    ".sqlite3",
    ".woff",
    ".woff2",
}

PLACEHOLDER_RE = re.compile(
    r"(?i)(?:"
    r"example|sample|dummy|fake|placeholder|changeme|replace[_-]?me|"
    r"your[-_ ]|xxx|token_for|not[_-]?real|legacy_v1_key|"
    r"user:password|localhost"
    r")"
)
TRACKED_ENV_RE = re.compile(r"(^|/)\.env(?:$|\.)")
ENV_EXAMPLE_RE = re.compile(r"(^|/)\.env(?:\.example|(?:\.[^/]+)+\.example)$")
ENV_SECRET_RE = re.compile(
    r"^(?:export\s+)?"
    r"([A-Z][A-Z0-9_]*_(?:KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL))"
    r"\s*=\s*(.+?)\s*(?:#.*)?$"
)
GENERIC_LITERAL_RE = re.compile(
    r"(?i)\b(?:api[_-]?key|apikey|secret[_-]?key|access[_-]?token|"
    r"auth[_-]?token|bearer[_-]?token|client[_-]?secret|private[_-]?token|"
    r"password|passwd|pwd)\b\s*[:=]\s*([\"'])([^\"']{12,})\1"
)

KNOWN_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("github_fine_grained_pat", re.compile(r"github_pat_[A-Za-z0-9_]{20,}")),
    ("github_classic_pat", re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{36,}\b")),
    ("openai_or_compatible_key", re.compile(r"\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{20,}\b")),
    ("anthropic_key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}\b")),
    ("xai_key", re.compile(r"\bxai-[A-Za-z0-9_-]{20,}\b")),
    ("aws_access_key_id", re.compile(r"\b(?:AKIA|ASIA|AIDA|AROA)[A-Z0-9]{16}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b")),
    ("slack_webhook", re.compile(r"https://hooks\.slack\.com/services/[A-Za-z0-9/+-]{20,}")),
    ("stripe_live_key", re.compile(r"\b(?:sk|rk)_live_[0-9A-Za-z]{16,}\b")),
    ("pypi_token", re.compile(r"\bpypi-[A-Za-z0-9_-]{50,}\b")),
    ("npm_token", re.compile(r"\bnpm_[A-Za-z0-9]{36}\b")),
    ("huggingface_token", re.compile(r"\bhf_[A-Za-z0-9]{30,}\b")),
    ("gitlab_pat", re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("url_basic_auth", re.compile(r"\b[a-zA-Z][a-zA-Z0-9+.-]*://[^/\s:@]{2,}:[^/\s:@]{6,}@[^/\s]+")),
    ("private_key_block", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
]


@dataclass(frozen=True)
class Finding:
    path: Path
    line: int
    rule: str
    secret: str
    preview: str


def git_files() -> list[Path]:
    output = subprocess.run(
        ["git", "ls-files", "-z"],
        check=True,
        stdout=subprocess.PIPE,
    ).stdout
    return [Path(p.decode()) for p in output.split(b"\0") if p]


def normalize_paths(paths: Iterable[str]) -> list[Path]:
    unique: dict[str, Path] = {}
    for raw in paths:
        if not raw:
            continue
        path = Path(raw)
        key = path.as_posix()
        unique[key] = path
    return list(unique.values())


def should_skip(path: Path) -> bool:
    if any(part in SKIP_DIRS for part in path.parts):
        return True
    if path.suffix.lower() in SKIP_SUFFIXES:
        return True
    if not path.exists() or not path.is_file():
        return True
    try:
        return path.stat().st_size > MAX_FILE_BYTES
    except OSError:
        return True


def is_allowed_placeholder(value: str) -> bool:
    stripped = value.strip().strip("\"'")
    if not stripped:
        return True
    if PLACEHOLDER_RE.search(stripped):
        return True
    return len(stripped) <= 10


def entropy(value: str) -> float:
    if not value:
        return 0.0
    counts = {char: value.count(char) for char in set(value)}
    return -sum((count / len(value)) * math.log2(count / len(value)) for count in counts.values())


def looks_like_secret_literal(value: str) -> bool:
    value = value.strip()
    if is_allowed_placeholder(value):
        return False
    if len(value) < 20:
        return False
    return entropy(value) >= 3.5


def uses_env_assignment_syntax(path: Path) -> bool:
    """Whether NAME=value on this path represents an environment assignment."""
    return bool(TRACKED_ENV_RE.search(path.as_posix())) or path.suffix.lower() in {
        ".bash", ".sh", ".zsh",
    }


def redact(value: str) -> str:
    value = value.strip()
    if len(value) <= 12:
        return "<redacted>"
    return f"{value[:6]}...{value[-4:]}"


def redact_line(line: str, secret: str) -> str:
    return line.rstrip("\n").replace(secret, redact(secret))[:240]


def scan_line(path: Path, line_no: int, line: str) -> list[Finding]:
    findings: list[Finding] = []

    env_match = ENV_SECRET_RE.search(line) if uses_env_assignment_syntax(path) else None
    if env_match:
        value = env_match.group(2).strip().strip("\"'")
        if looks_like_secret_literal(value):
            findings.append(
                Finding(path, line_no, "env_secret_assignment", value, redact_line(line, value))
            )

    literal_match = GENERIC_LITERAL_RE.search(line)
    if literal_match:
        value = literal_match.group(2)
        if looks_like_secret_literal(value):
            findings.append(
                Finding(path, line_no, "generic_secret_literal", value, redact_line(line, value))
            )

    for rule, pattern in KNOWN_PATTERNS:
        for match in pattern.finditer(line):
            value = match.group(0)
            if is_allowed_placeholder(value):
                continue
            findings.append(Finding(path, line_no, rule, value, redact_line(line, value)))

    return findings


def scan_file(path: Path) -> list[Finding]:
    if should_skip(path):
        return []

    posix_path = path.as_posix()
    if TRACKED_ENV_RE.search(posix_path) and not ENV_EXAMPLE_RE.search(posix_path):
        return [
            Finding(
                path,
                1,
                "tracked_env_file",
                posix_path,
                "tracked .env files are not allowed; commit a .example template instead",
            )
        ]

    try:
        raw = path.read_bytes()
    except OSError:
        return []
    if b"\0" in raw[:4096]:
        return []

    text = raw.decode("utf-8", errors="ignore")
    findings: list[Finding] = []
    for line_no, line in enumerate(text.splitlines(), 1):
        findings.extend(scan_line(path, line_no, line))
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan tracked text files for committed secrets.")
    parser.add_argument("paths", nargs="*", help="Specific files to scan, usually passed by pre-commit.")
    parser.add_argument("--all", action="store_true", help="Scan all git-tracked files.")
    args = parser.parse_args()

    paths = git_files() if args.all or not args.paths else normalize_paths(args.paths)
    findings: list[Finding] = []
    seen: set[tuple[str, int, str, str]] = set()
    for path in paths:
        for finding in scan_file(path):
            key = (finding.path.as_posix(), finding.line, finding.rule, redact(finding.secret))
            if key in seen:
                continue
            seen.add(key)
            findings.append(finding)

    if not findings:
        print(f"Secret scan passed: {len(paths)} file(s) checked.")
        return 0

    print("Secret scan failed. Do not commit real credentials.")
    for finding in findings:
        print(
            f"  {finding.path}:{finding.line}: {finding.rule}: "
            f"{redact(finding.secret)} | {finding.preview}"
        )
    return 1


if __name__ == "__main__":
    sys.exit(main())
